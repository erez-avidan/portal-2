"""Compare production sort and packet loops with the a43d5bd algorithms."""
import os
from pathlib import Path
import shlex
import subprocess
import tempfile

game = Path(__file__).resolve().parents[1]
client = (game / "client/clientleafsystem.cpp").read_text("latin1")
server = (game / "server/portal2/paint_database.cpp").read_text("latin1")
sort = client[client.index("enum { TRANSLUCENT_INSERTION_LIMIT"):client.index("// Extracts static props")]
packet = server[server.index("static int GatherPaintPacket"):server.index("void CPaintDatabase::PreClientUpdate")]

cpp = r"""
#include <algorithm>
#include <alloca.h>
#include <cassert>
#include <chrono>
#include <cmath>
#include <cstdio>
#include <cstring>
#include <random>
#include <vector>

struct Vector {
    float x,y,z;
    void Init() { x=y=z=0; }
    void operator+=(Vector v) { x+=v.x; y+=v.y; z+=v.z; }
    void operator*=(float s) { x*=s; y*=s; z*=s; }
};
void VectorAdd(Vector a,Vector b,Vector &out) { out=a; out+=b; }
void VectorSubtract(Vector a,Vector b,Vector &out) { b*=-1; VectorAdd(a,b,out); }
float DotProduct(Vector a,Vector b) { return a.x*b.x+a.y*b.y+a.z*b.z; }
struct CClientRenderablesList { struct CEntry { int id,flags; }; };
using Entry=CClientRenderablesList::CEntry;
struct BuildRenderListInfo_t { Vector m_vecMins,m_vecMaxs; };
struct CClientLeafSystem {
    static void SortEntities(const Vector&,const Vector&,Entry*,BuildRenderListInfo_t**,int);
};
template<class T,int N> struct CUtlVectorFixedGrowable {
    T local[N];
    std::vector<T> extra;
    void EnsureCount(int n) { if(n>N) extra.resize(n); }
    T *Base() { return extra.empty()?local:extra.data(); }
};
#define stackalloc alloca
#define stackfree(p) ((void)0)
#define IsFinite std::isfinite
""" + sort + r"""
struct CBaseEntity {};
struct Paint { CBaseEntity *hBrushEntity; int type; float radius,alpha; Vector location; };
using PaintLocationConstIter=const Paint*;
""" + packet + r"""
void oldSort(const Vector &origin,const Vector &forward,Entry *entries,BuildRenderListInfo_t **info,int n) {
    if(n<=1) return;
    float d[4096];
    for(int i=0;i<n;++i) {
        Vector center,delta;
        VectorAdd(info[i]->m_vecMins,info[i]->m_vecMaxs,center);
        center*=.5f;
        VectorSubtract(center,origin,delta);
        d[i]=DotProduct(delta,forward);
    }
    for(int step=4;step;step>>=1)
        for(int i=0;i<n-step;i+=step)
            if(d[i]>d[i+step]) {
                std::swap(entries[i],entries[i+step]);
                std::swap(d[i],d[i+step]);
                i=i==0?-step:i-2*step;
            }
}
int oldPacket(const Paint *first,const Paint *end,CBaseEntity *brush,int cap,Vector &center) {
    auto p=first;
    while(p!=end && p->hBrushEntity==brush && p->type==first->type) ++p;
    int n=std::min(int(p-first),cap);
    center.Init();
    for(int j=0;j<n;++j) center+=first[j].location;
    center*=1.f/n;
    return n;
}
volatile unsigned checksum;
template<class F> double timeUs(int reps,F run) {
    double samples[5];
    using Clock=std::chrono::steady_clock;
    for(double &s:samples) {
        auto start=Clock::now();
        for(int i=0;i<reps;++i) run();
        s=std::chrono::duration<double,std::micro>(Clock::now()-start).count()/reps;
    }
    std::sort(samples,samples+5);
    return samples[2];
}
std::mt19937 rng(4321);
void checkSort(int n,int mode,bool bench) {
    std::vector<Entry> before(n),after(n),original(n);
    std::vector<BuildRenderListInfo_t> bounds(n);
    std::vector<BuildRenderListInfo_t*> info(n);
    for(int i=0;i<n;++i) {
        float z=mode==0?float(rng()%100000):mode==1?float(n-i):mode==2?float(i):float(rng()%5);
        if(mode==4 && i%17==0) z=NAN;
        bounds[i]={{0,0,z-1},{0,0,z+1}};
        info[i]=&bounds[i];
        original[i]={i,~i};
    }
    auto run=[&](decltype(&oldSort) fn,std::vector<Entry> &result) {
        result=original;
        fn({0,0,0},{0,0,1},result.data(),info.data(),n);
        if(n) checksum+=result[n/2].id;
    };
    run(oldSort,before);
    run(CClientLeafSystem::SortEntities,after);
    for(int i=0;i<n;++i) assert(before[i].id==after[i].id && before[i].flags==after[i].flags);
    if(!bench) return;
    int reps=std::max(1,8192/n);
    double a=timeUs(reps,[&]{run(oldSort,before);});
    double b=timeUs(reps,[&]{run(CClientLeafSystem::SortEntities,after);});
    printf("sort %s %d %.3f -> %.3f us (%.2fx)\n",mode==0?"random":mode==1?"reverse":"ordered",n,a,b,a/b);
}
void checkPackets(int n,int cap,bool oneGroup,bool bench) {
    CBaseEntity brushes[3];
    std::vector<Paint> v(n);
    for(int i=0;i<n;++i) {
        auto &p=v[i];
        p.hBrushEntity=oneGroup?nullptr:&brushes[(i/137)%3];
        p.type=oneGroup?0:(i/91)%4;
        p.location={float(int(rng()%65536)-32768)/7,float(i)/3,-float(i)/19};
    }
    auto run=[&](decltype(&oldPacket) fn,bool verify) {
        for(int i=0;i<n;) {
            Vector center;
            int count=fn(&v[i],v.data()+n,v[i].hBrushEntity,cap,center);
            assert(count>0 && count<=cap);
            if(verify) {
                Vector ref;
                assert(count==oldPacket(&v[i],v.data()+n,v[i].hBrushEntity,cap,ref));
                assert(!std::memcmp(&ref,&center,sizeof ref));
            }
            checksum+=count+int(center.x);
            i+=count;
        }
    };
    run(GatherPaintPacket,true);
    if(!bench) return;
    int reps=32768/n;
    double a=timeUs(reps,[&]{run(oldPacket,false);});
    double b=timeUs(reps,[&]{run(GatherPaintPacket,false);});
    printf("packet %s %d %.3f -> %.3f us (%.2fx)\n",oneGroup?"same":"mixed",n,a,b,a/b);
}
int main() {
    for(int n=0;n<260;++n) {
        for(int mode=0;mode<5;++mode) checkSort(n,mode,false);
        for(int cap:{1,37,79,80}) for(bool same:{false,true}) checkPackets(n,cap,same,false);
    }
    for(int n:{511,513,1023,2049,4095}) {
        checkSort(n,3,false);
        checkSort(n,4,false);
        checkPackets(n,80,false,false);
    }
    for(int n:{8,32,128,512,2048,4096}) {
        for(int mode=0;mode<3;++mode) checkSort(n,mode,true);
        for(bool same:{false,true}) checkPackets(n,80,same,true);
    }
}
"""
with tempfile.TemporaryDirectory() as directory:
    exe = Path(directory) / "test"
    flags = shlex.split(os.environ.get("CXXFLAGS", "-O2"))
    subprocess.run(["g++", *flags, "-std=c++14", "-x", "c++", "-", "-o", exe],
                   input=cpp, text=True, check=True)
    subprocess.run([exe], check=True)
