"""Run with python3. Exercise the production loops without linking the engine."""
from pathlib import Path
import subprocess
import tempfile

game = Path(__file__).resolve().parents[1]
server = (game / "server/portal2/paint_database.cpp").read_text("latin1")
client = (game / "client/clientleafsystem.cpp").read_text("latin1")


def section(source, start, end):
    first = source.index(start)
    return source[first:source.index(end, first)]


cpp = r"""
#include <algorithm>
#include <cassert>
#include <chrono>
#include <cmath>
#include <cstdio>
#include <numeric>
#include <random>
#include <vector>

template<class T> struct CUtlVector : std::vector<T> {
    int Count() const { return this->size(); }
    void EnsureCount(int n) { this->resize(n); }
    T *Base() { return this->data(); }
    int AddToTail(T x) { this->push_back(x); return Count()-1; }
    void FastRemove(int i) { (*this)[i]=this->back(); this->pop_back(); }
    void RemoveAll() { this->clear(); }
    void RemoveMultiple(int i,int n) { this->erase(this->begin()+i,this->begin()+i+n); }
};
struct Vector {
    float x,y,z;
    bool IsValid() const { return std::isfinite(x)&&std::isfinite(y)&&std::isfinite(z); }
    float operator[](int i) const { return i==0?x:i==1?y:z; }
    Vector operator-(Vector b) const { return {x-b.x,y-b.y,z-b.z}; }
    float DistToSqr(Vector b) const {
        Vector d=*this-b;
        return d.x*d.x+d.y*d.y+d.z*d.z;
    }
};
Vector VectorMin(Vector a,Vector b) { return {std::min(a.x,b.x),std::min(a.y,b.y),std::min(a.z,b.z)}; }
Vector VectorMax(Vector a,Vector b) { return {std::max(a.x,b.x),std::max(a.y,b.y),std::max(a.z,b.z)}; }
struct PaintLocationData_t { int hBrushEntity,type,id; float alpha; Vector location; };
using PaintLocationVector_t=CUtlVector<PaintLocationData_t>;
struct Threshold { float value; float GetFloat() const { return value; } } paint_location_distance_threshold_square;
""" + section(server, "static bool IsRepeatedPaint", "#define MAX_CHANGE") + r"""
void reference(PaintLocationVector_t &v) {
    float threshold=paint_location_distance_threshold_square.GetFloat();
    for(int i=0;i<v.Count();++i) {
        const auto a=v[i];
        for(int j=i+1;j<v.Count();) {
            if(a.hBrushEntity==v[j].hBrushEntity && a.type==v[j].type &&
               a.location.DistToSqr(v[j].location)<threshold) v.FastRemove(j);
            else ++j;
        }
    }
}

#define Assert assert
struct Queue {
    struct Record { int m_nDirtyIndex; char padding[72]; };
    std::vector<Record> m_Renderables;
    CUtlVector<unsigned short> m_DirtyRenderables;
    explicit Queue(int n):m_Renderables(n) { m_DirtyRenderables.reserve(n); }
    void add(int handle) {
        auto &info=m_Renderables[handle];
""" + section(client, "info.m_nDirtyIndex = ", "\n") + r"""
    }
    void remove(int handle) {
""" + section(client, "const int i = m_Renderables[handle].m_nDirtyIndex", "\n\t}") + r"""
    }
    void finish(int nDirty) {
        int i;
""" + section(client, "m_DirtyRenderables.RemoveMultiple( 0, nDirty );", "\n\t}") + r"""
    }
};
std::mt19937 rng(431);
void verify(PaintLocationVector_t v) {
    auto expected=v;
    reference(expected);
    RemoveRepeatedPaintData(v);
    assert(v.size()==expected.size());
    for(int i=0;i<v.Count();++i) assert(v[i].id==expected[i].id);
}
template<class F> double micros(F fn,int repeats) {
    using clock=std::chrono::steady_clock;
    double times[5];
    for(auto &time:times) {
        auto start=clock::now();
        for(int i=0;i<repeats;++i) fn();
        time=std::chrono::duration<double,std::micro>(clock::now()-start).count()/repeats;
    }
    std::sort(times,times+5);
    return times[2];
}
volatile unsigned checksum;
int main() {
    for(int t=0;t<2000;++t) {
        PaintLocationVector_t v;
        int n=rng()%500;
        int width=1+rng()%180;
        float thresholds[]={0,-1,1,25,100,256};
        paint_location_distance_threshold_square.value=thresholds[t%6];
        for(int i=0;i<n;++i) {
            Vector p={float(rng()%width),float(rng()%10),float(rng()%10)};
            if(i && rng()%4==0) p=v[rng()%i].location;
            if(t%3==1) std::swap(p.x,p.y);
            if(t%3==2) std::swap(p.x,p.z);
            v.push_back({int(rng()%2),int(rng()%3),i,1,p});
        }
        verify(v);
    }
    paint_location_distance_threshold_square.value=25;
    for(int n:{16,128,512,2048}) {
        Queue q(n);
        for(int i=0;i<n;++i) q.add(i);
        q.finish(n/2);
        for(int i=0;i<n/2;++i) q.add(i);
        std::vector<int> ids(n);
        std::iota(ids.begin(),ids.end(),0);
        std::shuffle(ids.begin(),ids.end(),rng);
        for(int id:ids) q.remove(id);
        assert(!q.m_DirtyRenderables.Count());
        for(int mode=0;mode<3;++mode) {
            PaintLocationVector_t v;
            int width=mode==0?1024:mode==1?64:4;
            for(int i=0;i<n;++i)
                v.push_back({1,1,i,1,{float(rng()%width),float(rng()%width),0}});
            verify(v);
            auto bench=[&](void (*fn)(PaintLocationVector_t&)){
                return micros([&]{auto copy=v; fn(copy); checksum+=copy.Count();},16384/n);
            };
            double before=bench(reference), after=bench(RemoveRepeatedPaintData);
            printf("paint n=%d width=%d %.2f -> %.2f us (%.2fx)\n",n,width,before,after,before/after);
        }
        auto queueBench=[&](bool indexed) {
            return micros([&]{
                for(int i=0;i<n;++i) {
                    if(indexed) q.add(i); else q.m_DirtyRenderables.AddToTail(i);
                }
                for(int id:ids) {
                    auto &v=q.m_DirtyRenderables;
                    if(indexed) q.remove(id);
                    else {
                        int j=0;
                        while(v[j]!=id) ++j;
                        v.FastRemove(j);
                    }
                    if(v.Count()) checksum+=v[0];
                }
            },16384/n);
        };
        double oldTime=queueBench(false), newTime=queueBench(true);
        printf("queue n=%d %.2f -> %.2f us (%.2fx)\n",n,oldTime,newTime,oldTime/newTime);
    }
}
"""
with tempfile.TemporaryDirectory() as directory:
    exe = Path(directory) / "test"
    subprocess.run(["g++", "-O2", "-std=c++14", "-x", "c++", "-", "-o", exe],
                   input=cpp, text=True, check=True)
    subprocess.run([exe], check=True)
