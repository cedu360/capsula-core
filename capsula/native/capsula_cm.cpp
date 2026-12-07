// capsula_cm.cpp -- Capsula CM v2: context-mixing DIRETO (sem BWT)
// =====================================================================
// Carlos Eduardo / 2026
// Arquitetura nova (estilo lpaq/paq), com os 9 Reinos no nucleo:
//   - SEM BWT/MTF: modela o fluxo de bytes cru, bit a bit.
//   - Ensemble de contextos de ordem 0..6 + reino-trajetoria + MATCH MODEL.
//   - 9 Reinos temperam cada hash de contexto e fazem o gating do mixer
//     ("elevador": o reino do byte anterior escolhe o banco de pesos).
//   - Mixer logistico gated por (reino x posicao do bit) + cadeia APM/SSE.
// Round-trip verificado bit-a-bit e' a regra.
//   g++ -O3 -march=native -ffast-math -std=c++17 -static -o capsula_cm.exe capsula_cm.cpp

#include <cstdio>
#include <cstdint>
#include <cstring>
#include <cstdlib>
#include <vector>
#include <string>
#include <chrono>
#include <algorithm>
#include <cmath>
#include <thread>

// ===================== 9 REINOS =====================
static int BYTE_R[256];
static int digital_root(int n){ if(n<=0)return 9; while(n>9){int s=0;while(n){s+=n%10;n/=10;}n=s;} return n; }
static int byte_reino(int b){ if(b==0)return 9; int s=0; for(int p=1;p<=8;p++) if((b>>(8-p))&1)s+=p; return digital_root(s);}
static void init_9reinos(){ for(int b=0;b<256;b++) BYTE_R[b]=byte_reino(b); }

// ===================== ARITHMETIC CODER =====================
constexpr int PRECISION=32;
constexpr uint64_t TOP_VALUE=(1ULL<<PRECISION)-1, HALF=1ULL<<(PRECISION-1), QTR=1ULL<<(PRECISION-2), TQTR=3*QTR;
constexpr uint32_t PSCALE=4096;
// tabela pre-calculada do logit (stretch): troca o logf por lookup -> mesma matematica, MUITO mais rapido
static float STRETCH[PSCALE+1];
static void init_stretch(){ for(int v=0;v<=(int)PSCALE;v++){ float p=(float)v/PSCALE; if(p<0.0001f)p=0.0001f; if(p>0.9999f)p=0.9999f; STRETCH[v]=logf(p/(1.0f-p)); } }

class ArithEncoder{
public:
    uint64_t low=0,high=TOP_VALUE; int pending=0;
    std::vector<uint8_t> out; uint8_t cur=0; int cn=0;
    inline void emit_bit(int b){ cur=(cur<<1)|(b&1); if(++cn==8){out.push_back(cur);cur=0;cn=0;} }
    inline void emit(int b){ emit_bit(b); for(int i=0;i<pending;i++) emit_bit(1-b); pending=0; }
    void encode(uint32_t cl,uint32_t ch,uint32_t tot){
        uint64_t r=high-low+1; high=low+(r*ch)/tot-1; low=low+(r*cl)/tot;
        while(true){
            if(high<HALF) emit(0);
            else if(low>=HALF){emit(1);low-=HALF;high-=HALF;}
            else if(low>=QTR&&high<TQTR){pending++;low-=QTR;high-=QTR;}
            else break;
            low=(low<<1)&TOP_VALUE; high=((high<<1)|1)&TOP_VALUE;
        }
    }
    std::vector<uint8_t> finish(){ pending++; if(low<QTR)emit(0); else emit(1); if(cn>0)out.push_back(cur<<(8-cn)); return out; }
};
class ArithDecoder{
public:
    const uint8_t* data; size_t dlen; size_t bp=0; uint64_t low=0,high=TOP_VALUE,val=0;
    ArithDecoder(const uint8_t* d,size_t n):data(d),dlen(n){ for(int i=0;i<PRECISION;i++) val=(val<<1)|nb(); }
    inline int nb(){ if((bp>>3)>=dlen)return 0; int b=(data[bp>>3]>>(7-(bp&7)))&1; bp++; return b; }
    inline uint32_t get(uint32_t tot){ uint64_t r=high-low+1; return (uint32_t)(((val-low+1)*tot-1)/r); }
    void adv(uint32_t cl,uint32_t ch,uint32_t tot){
        uint64_t r=high-low+1; high=low+(r*ch)/tot-1; low=low+(r*cl)/tot;
        while(true){
            if(high<HALF){}
            else if(low>=HALF){val-=HALF;low-=HALF;high-=HALF;}
            else if(low>=QTR&&high<TQTR){val-=QTR;low-=QTR;high-=QTR;}
            else break;
            low=(low<<1)&TOP_VALUE; high=((high<<1)|1)&TOP_VALUE; val=((val<<1)|nb())&TOP_VALUE;
        }
    }
};
inline void enc_bit(ArithEncoder& e,int bit,uint32_t p1){ if(p1<1)p1=1; if(p1>PSCALE-1)p1=PSCALE-1; uint32_t p0=PSCALE-p1; if(bit==0)e.encode(0,p0,PSCALE); else e.encode(p0,PSCALE,PSCALE); }
inline int dec_bit(ArithDecoder& d,uint32_t p1){ if(p1<1)p1=1; if(p1>PSCALE-1)p1=PSCALE-1; uint32_t p0=PSCALE-p1; uint32_t t=d.get(PSCALE); if(t<p0){d.adv(0,p0,PSCALE);return 0;} d.adv(p0,PSCALE,PSCALE); return 1; }

// ===================== CTab (tabela fixa + contadores) =====================
struct CTab{
    std::vector<uint16_t> c0,c1; std::vector<uint8_t> chk; uint32_t mask;
    CTab(int bits):c0((size_t)1<<bits,0),c1((size_t)1<<bits,0),chk((size_t)1<<bits,0),mask(((uint32_t)1<<bits)-1){}
    static inline uint32_t Hh(uint64_t k){ k*=0x9E3779B97F4A7C15ULL; return (uint32_t)(k>>40); }
    inline uint32_t I(uint64_t k) const{ return Hh(k)&mask; }
    inline uint32_t pp(uint64_t k) const{ uint64_t h=k*0x9E3779B97F4A7C15ULL; uint32_t i=(uint32_t)(h>>40)&mask; uint8_t ck=(uint8_t)(h>>32);
        if(chk[i]!=ck) return PSCALE/2;                       // slot de outro contexto -> neutro (nao conta lixo)
        uint32_t a=c0[i],b=c1[i],t=a+b; if(t<1)return PSCALE/2; uint64_t num=((uint64_t)b*2+1)*PSCALE; uint32_t p=(uint32_t)(num/((uint64_t)t*2+2)); if(p<1)p=1; if(p>PSCALE-1)p=PSCALE-1; return p; }
    inline void up(uint64_t k,int bit){ uint64_t h=k*0x9E3779B97F4A7C15ULL; uint32_t i=(uint32_t)(h>>40)&mask; uint8_t ck=(uint8_t)(h>>32);
        if(chk[i]!=ck){ chk[i]=ck; c0[i]=0; c1[i]=0; }         // reivindica o slot limpo
        if(bit){ if(c1[i]<65500)c1[i]++; if(c0[i]>6)c0[i]=(uint16_t)(6+((c0[i]-6)*3>>2)); }
        else   { if(c0[i]<65500)c0[i]++; if(c1[i]>6)c1[i]=(uint16_t)(6+((c1[i]-6)*3>>2)); }
    }
};

// ===================== Mixer logistico gated =====================
struct Mixer{
    int N,NCTX; std::vector<float> w,bias,lastl; float lr; int sel; uint32_t lastpm;
    Mixer(int n,int nctx,float lrr):N(n),NCTX(nctx),w((size_t)nctx*n,0.2f),bias(nctx,0.0f),lastl(n,0.0f),lr(lrr),sel(0),lastpm(PSCALE/2){}
    static inline float logit(float p){ if(p<0.0001f)p=0.0001f; if(p>0.9999f)p=0.9999f; return logf(p/(1.0f-p)); }
    static inline float sq(float x){ if(x>30)return 1.0f; if(x<-30)return 0.0f; return 1.0f/(1.0f+expf(-x)); }
    inline void select(int c){ sel=(c<0)?0:(c%NCTX); }
    uint32_t mix(const uint32_t* p){
        float* W=&w[(size_t)sel*N]; float s=bias[sel];
        for(int i=0;i<N;i++){ lastl[i]=STRETCH[p[i]]; s+=W[i]*lastl[i]; }   // logit por tabela (mesmo valor, sem logf)
        float pm=sq(s); uint32_t r=(uint32_t)(pm*PSCALE); if(r<1)r=1; if(r>PSCALE-1)r=PSCALE-1; lastpm=r; return r;
    }
    void learn(int bit){ float* W=&w[(size_t)sel*N]; float err=(float)bit-(float)lastpm/PSCALE; for(int i=0;i<N;i++)W[i]+=lr*err*lastl[i]; bias[sel]+=lr*err; }
};

// ===================== APM / SSE =====================
struct APM{
    int N; std::vector<float> t; int idx; float wf;
    static inline float sq(float x){ if(x>20)return 0.99999f; if(x<-20)return 0.00001f; return 1.0f/(1.0f+expf(-x)); }
    static inline float st(float p){ if(p<0.00001f)p=0.00001f; if(p>0.99999f)p=0.99999f; return logf(p/(1.0f-p)); }
    APM(int n):N(n),t((size_t)n*33),idx(0),wf(0){ for(int c=0;c<N;c++)for(int j=0;j<33;j++)t[c*33+j]=sq((float)(j-16)/2.0f); }
    uint32_t pp(uint32_t pin,int cxt){ if(cxt<0)cxt=0; if(cxt>=N)cxt=N-1; float p=(float)pin/PSCALE; float s=(st(p)+8.0f)*2.0f; if(s<0)s=0; if(s>31.999f)s=31.999f; int j=(int)s; wf=s-j; idx=cxt*33+j; float o=t[idx]*(1.0f-wf)+t[idx+1]*wf; uint32_t r=(uint32_t)(o*PSCALE); if(r<1)r=1; if(r>PSCALE-1)r=PSCALE-1; return r; }
    void update(int bit){ const float rate=0.02f; float tg=(float)bit; t[idx]+=rate*(tg-t[idx]); t[idx+1]+=rate*(tg-t[idx+1]); }
};

// ===================== StateMap: estado -> probabilidade ADAPTATIVA =====================
struct StateMap{
    std::vector<uint32_t> t; uint32_t cxt;
    StateMap(int n):t((size_t)n,1u<<31),cxt(0){}
    inline uint32_t pp(uint32_t cx){ cxt=cx; return t[cx]>>20; }   // 12-bit prob
    inline void up(int bit){
        uint32_t v=t[cxt]; uint32_t n=v&1023, p=v>>10;            // p e' 22-bit
        if(n<1023){ v++; n++; }
        int32_t err=(int32_t)((uint32_t)(bit?1:0)<<22)-(int32_t)p;
        p=(uint32_t)((int32_t)p + err/(int)(n+2));                 // taxa diminui com n
        t[cxt]=(p<<10)|(v&1023);
    }
};
// ===================== Indirect: bit-history do contexto -> StateMap =====================
struct Indirect{
    std::vector<uint8_t> hist; StateMap sm; uint32_t hmask;
    Indirect(int hbits):hist((size_t)1<<hbits,0),sm(1<<16),hmask(((uint32_t)1<<hbits)-1){}
    inline uint32_t predict(uint64_t ctxh,uint32_t c0){
        uint32_t hi=CTab::Hh(ctxh)&hmask; uint8_t h=hist[hi];
        return sm.pp((((uint32_t)h)<<8)|(c0&0xFF));               // (padrao recente, posicao) -> prob
    }
    inline void update(uint64_t ctxh,uint32_t c0,int bit){
        (void)c0; uint32_t hi=CTab::Hh(ctxh)&hmask;
        sm.up(bit); hist[hi]=(uint8_t)((hist[hi]<<1)|(bit&1));
    }
};

// ===================== contexto -> hash =====================
static inline uint64_t fnv_ctx(const uint8_t* end,int k,int reino){
    uint64_t h=1469598103934665603ULL;
    for(int i=0;i<k;i++){ h=(h^(uint64_t)end[-1-i])*1099511628211ULL; }
    h=h*1099511628211ULL + (uint64_t)(reino+1);
    return h;
}
static inline uint64_t mixkey(uint64_t base,uint32_t c0){ return base ^ (c0*0x9E3779B97F4A7C15ULL); }
static const int SP1[]={2,4};    static const int NSP1=2;
static const int SP2[]={1,3,5};  static const int NSP2=3;
static const int SP3[]={1,2,4};  static const int NSP3=3;
static const int SP4[]={3,6};    static const int NSP4=2;
static const int SP5[]={2,5};    static const int NSP5=2;
static inline uint64_t sparse_h(const uint8_t* end,const int* offs,int n,int reino,size_t avail,uint64_t salt){
    uint64_t h=1469598103934665603ULL ^ salt;
    for(int i=0;i<n;i++){ uint8_t b=((size_t)offs[i]<=avail)? end[-offs[i]]:0; h=(h^(uint64_t)b)*1099511628211ULL; }
    h=h*1099511628211ULL+(uint64_t)(reino+1); return h;
}

// ===================== motor =====================
static const int ORDERS[]={0,1,2,3,4,5,6,7,8,10};
static const int NORD=10;
// eixo dos 9 Reinos: 0=anel da materia {1,2,4,8,7,5}, 1=porta {3,6}, 2=ancora {9}, 3=sentinela
static const int AXIS[10]={3,0,0,1,0,0,1,0,0,2};
static const int NMODELS=NORD+5+8+1+3+3;    // bit-history FSM tambem em palavra + ordens 1,5 (+4)
static const int MATCH_MINLEN=4;
static const int MATCH2_MINLEN=6;
static const int MATCH3_MINLEN=8;

template<bool ENC>
static std::vector<uint8_t> codec(const std::vector<uint8_t>& in, ArithDecoder* dec, uint32_t N){
    // tabelas dos modelos de ordem
    std::vector<CTab> ord; ord.reserve(NORD);
    const int ordbits[]={12,18,20,24,24,24,24,24,24,24};
    for(int i=0;i<NORD;i++) ord.emplace_back(ordbits[i]);
    CTab traj(16);                            // reino-trajetoria (doubling)
    CTab sp1(20), sp2(20), sp3(20), sp4(20), sp5(20);   // contextos esparsos / com saltos
    Indirect ind2(20), ind4(20), ind3(20), ind6(20);   // modelos indiretos (bit-history)
    Indirect indW0(20), indW1(20), ind1(20), ind5(20); // FSM bit-history extra: palavra(0/1) + ordens 1,5
    CTab wm0(24), wm1(24), wm2(24);                     // WORD MODELS: palavra / +anterior / +2anteriores
    // ELEVADOR 3-6-9: mixer de 2 camadas.
    // Camada 1 -- "andares": cada mixer ve os modelos por um contexto diferente.
    Mixer mA(NMODELS,10,0.0015f);             // andar: reino do byte anterior
    Mixer mB(NMODELS,256,0.0015f);            // andar: byte parcial (order-0)
    Mixer mC(NMODELS,8,0.0015f);              // andar: posicao do bit
    Mixer mD(NMODELS,4*8,0.0015f);            // andar: eixo (anel/porta/ancora) x bitpos
    Mixer mE(NMODELS,256,0.0015f);            // andar: byte ANTERIOR (ordem-1) -- novo
    // Camada 2 -- o elevador final: combina os 5 andares, gated pelo reino (9 = ancora).
    Mixer mL2(5,10,0.0020f);
    APM apmA(256), apmB(256);                  // SSE: calibra por byte-parcial (c0) e por byte-anterior (ordem-1)
    // match model
    std::vector<uint8_t> buf; buf.reserve(ENC?in.size():N);
    std::vector<uint32_t> mht((size_t)1<<24,0); uint32_t mhmask=((uint32_t)1<<24)-1;
    uint32_t mptr=0; uint32_t mlen=0;
    std::vector<uint32_t> mht2((size_t)1<<24,0); uint32_t mhmask2=((uint32_t)1<<24)-1;
    uint32_t mptr2=0; uint32_t mlen2=0;
    std::vector<uint32_t> mht3((size_t)1<<24,0); uint32_t mhmask3=((uint32_t)1<<24)-1;
    uint32_t mptr3=0; uint32_t mlen3=0;

    ArithEncoder enc;
    std::vector<uint8_t> outbytes; if(!ENC) outbytes.reserve(N);
    uint32_t total = ENC? (uint32_t)in.size() : N;

    uint64_t base[NORD]; uint64_t tbase;
    uint64_t word_h=0, pword_h=0, ppword_h=0; // palavra em construcao / anterior / 2-anterior
    for(uint32_t pos=0; pos<total; pos++){
        const uint8_t* end = buf.data()+buf.size();
        int reino1 = buf.size()>=1? BYTE_R[end[-1]]:0;
        int reino2 = buf.size()>=2? BYTE_R[end[-2]]:0;
        for(int i=0;i<NORD;i++){ int kk=ORDERS[i]; if(kk>(int)buf.size())kk=(int)buf.size(); base[i]=fnv_ctx(end,kk,reino1); }
        tbase = (uint64_t)(reino1+1)*131 + (uint64_t)(reino2+1)*7919; // trajetoria de reinos
        uint64_t s1base = sparse_h(end,SP1,NSP1,reino1,buf.size(),0x1111ULL);
        uint64_t s2base = sparse_h(end,SP2,NSP2,reino1,buf.size(),0x2222ULL);
        uint64_t s3base = sparse_h(end,SP3,NSP3,reino1,buf.size(),0x3333ULL);
        uint64_t s4base = sparse_h(end,SP4,NSP4,reino1,buf.size(),0x4444ULL);
        uint64_t s5base = sparse_h(end,SP5,NSP5,reino1,buf.size(),0x5555ULL);
        // WORD MODELS: contexto = palavra atual (e palavra atual XOR anterior)
        uint64_t wbase0 = word_h*0x9E3779B97F4A7C15ULL + 0x9171ULL;
        uint64_t wbase1 = (word_h ^ (pword_h*0x100000001B3ULL))*0x9E3779B97F4A7C15ULL + 0x9172ULL;
        uint64_t wbase2 = (word_h ^ (pword_h*0x100000001B3ULL) ^ (ppword_h*0xD1B54A32D192ED03ULL))*0x9E3779B97F4A7C15ULL + 0x9173ULL;

        // match: achar/continuar ponteiro
        uint32_t cur_mh=0xFFFFFFFFu;
        if(buf.size()>=MATCH_MINLEN){
            uint32_t h=0; for(int i=0;i<MATCH_MINLEN;i++) h=h*0x9E3779B1u + end[-1-i]; h&=mhmask; cur_mh=h;
            if(mlen==0){ uint32_t cand=mht[h]; if(cand!=0 && cand<buf.size()){ mptr=cand; mlen=1; } }
        }
        uint32_t cur_mh2=0xFFFFFFFFu;
        if(buf.size()>=MATCH2_MINLEN){
            uint32_t h=0; for(int i=0;i<MATCH2_MINLEN;i++) h=h*0x85EBCA77u + end[-1-i]; h&=mhmask2; cur_mh2=h;
            if(mlen2==0){ uint32_t cand=mht2[h]; if(cand!=0 && cand<buf.size()){ mptr2=cand; mlen2=1; } }
        }
        uint32_t cur_mh3=0xFFFFFFFFu;
        if(buf.size()>=MATCH3_MINLEN){
            uint32_t h=0; for(int i=0;i<MATCH3_MINLEN;i++) h=h*0xC2B2AE35u + end[-1-i]; h&=mhmask3; cur_mh3=h;
            if(mlen3==0){ uint32_t cand=mht3[h]; if(cand!=0 && cand<buf.size()){ mptr3=cand; mlen3=1; } }
        }

        uint32_t c0=1; uint8_t bbyte = ENC? in[pos]:0;
        for(int bp=7; bp>=0; bp--){
            int k=7-bp;
            uint32_t p[NMODELS];
            for(int i=0;i<NORD;i++) p[i]=ord[i].pp(mixkey(base[i],c0));
            p[NORD]=sp1.pp(mixkey(s1base,c0));
            p[NORD+1]=sp2.pp(mixkey(s2base,c0));
            p[NORD+2]=sp3.pp(mixkey(s3base,c0));
            p[NORD+3]=sp4.pp(mixkey(s4base,c0));
            p[NORD+4]=sp5.pp(mixkey(s5base,c0));
            p[NORD+5]=traj.pp(mixkey(tbase,c0));
            p[NORD+6]=ind2.predict(base[2],c0);
            p[NORD+7]=ind4.predict(base[4],c0);
            p[NORD+8]=ind3.predict(base[3],c0);
            p[NORD+9]=ind6.predict(base[6],c0);
            // match
            uint32_t pmm=PSCALE/2;
            if(mlen>0 && mptr<buf.size()){
                uint8_t mb=buf[mptr];
                uint32_t decoded=c0-(1u<<k);
                if((uint32_t)(mb>>(8-k))==decoded){
                    int pb=(mb>>(7-k))&1; uint32_t cf=mlen>32?32:mlen;
                    pmm = pb? (PSCALE-PSCALE/(cf+2)) : (PSCALE/(cf+2));
                }
            }
            p[NORD+10]=pmm;
            uint32_t pmm2=PSCALE/2;
            if(mlen2>0 && mptr2<buf.size()){
                uint8_t mb2=buf[mptr2];
                uint32_t decoded2=c0-(1u<<k);
                if((uint32_t)(mb2>>(8-k))==decoded2){
                    int pb2=(mb2>>(7-k))&1; uint32_t cf2=mlen2>32?32:mlen2;
                    pmm2 = pb2? (PSCALE-PSCALE/(cf2+2)) : (PSCALE/(cf2+2));
                }
            }
            p[NORD+11]=pmm2;
            uint32_t pmm3=PSCALE/2;
            if(mlen3>0 && mptr3<buf.size()){
                uint8_t mb3=buf[mptr3];
                uint32_t decoded3=c0-(1u<<k);
                if((uint32_t)(mb3>>(8-k))==decoded3){
                    int pb3=(mb3>>(7-k))&1; uint32_t cf3=mlen3>32?32:mlen3;
                    pmm3 = pb3? (PSCALE-PSCALE/(cf3+2)) : (PSCALE/(cf3+2));
                }
            }
            p[NORD+12]=pmm3;
            p[NORD+13]=wm0.pp(mixkey(wbase0,c0));
            p[NORD+14]=wm1.pp(mixkey(wbase1,c0));
            p[NORD+15]=wm2.pp(mixkey(wbase2,c0));
            p[NORD+16]=indW0.predict(wbase0,c0);
            p[NORD+17]=indW1.predict(wbase1,c0);
            p[NORD+18]=ind1.predict(base[1],c0);
            p[NORD+19]=ind5.predict(base[5],c0);

            // camada 1: 4 andares
            mA.select(reino1);
            mB.select(c0 & 255);
            mC.select(bp);
            mD.select(AXIS[reino1<10?reino1:0]*8 + bp);
            mE.select(buf.size()>=1? end[-1] : 0);
            uint32_t l2in[5]={ mA.mix(p), mB.mix(p), mC.mix(p), mD.mix(p), mE.mix(p) };
            // camada 2: o elevador final
            mL2.select(reino1);
            uint32_t pmix=mL2.mix(l2in);
            int lb1 = buf.size()>=1? end[-1] : 0;
            uint32_t a1 = apmA.pp(pmix, c0 & 0xFF);     // calibra por byte-parcial
            uint32_t a2 = apmB.pp(pmix, lb1 & 0xFF);    // calibra por byte-anterior (ordem-1)
            uint32_t pf = (pmix + a1 + 2*a2) >> 2;      // mistura 1:1:2 (nao substitui)
            if(pf<1)pf=1; if(pf>PSCALE-1)pf=PSCALE-1;

            int bit;
            if(ENC){ bit=(bbyte>>bp)&1; enc_bit(enc,bit,pf); }
            else   { bit=dec_bit(*dec,pf); }

            mA.learn(bit); mB.learn(bit); mC.learn(bit); mD.learn(bit); mE.learn(bit); mL2.learn(bit);
            apmA.update(bit); apmB.update(bit);
            for(int i=0;i<NORD;i++) ord[i].up(mixkey(base[i],c0),bit);
            sp1.up(mixkey(s1base,c0),bit);
            sp2.up(mixkey(s2base,c0),bit);
            sp3.up(mixkey(s3base,c0),bit);
            sp4.up(mixkey(s4base,c0),bit);
            sp5.up(mixkey(s5base,c0),bit);
            traj.up(mixkey(tbase,c0),bit);
            ind2.update(base[2],c0,bit);
            ind4.update(base[4],c0,bit);
            ind3.update(base[3],c0,bit);
            ind6.update(base[6],c0,bit);
            wm0.up(mixkey(wbase0,c0),bit);
            wm1.up(mixkey(wbase1,c0),bit);
            wm2.up(mixkey(wbase2,c0),bit);
            indW0.update(wbase0,c0,bit);
            indW1.update(wbase1,c0,bit);
            ind1.update(base[1],c0,bit);
            ind5.update(base[5],c0,bit);
            c0=(c0<<1)|bit;
        }
        uint8_t b = ENC? bbyte : (uint8_t)(c0&0xFF);
        if(!ENC) outbytes.push_back(b);
        // atualizar match
        if(mlen>0 && mptr<buf.size() && buf[mptr]==b){ mptr++; if(mlen<65535)mlen++; } else mlen=0;
        if(mlen2>0 && mptr2<buf.size() && buf[mptr2]==b){ mptr2++; if(mlen2<65535)mlen2++; } else mlen2=0;
        if(mlen3>0 && mptr3<buf.size() && buf[mptr3]==b){ mptr3++; if(mlen3<65535)mlen3++; } else mlen3=0;
        buf.push_back(b);
        if(cur_mh!=0xFFFFFFFFu) mht[cur_mh]=(uint32_t)(buf.size()-1);
        if(cur_mh2!=0xFFFFFFFFu) mht2[cur_mh2]=(uint32_t)(buf.size()-1);
        if(cur_mh3!=0xFFFFFFFFu) mht3[cur_mh3]=(uint32_t)(buf.size()-1);
        // atualizar estado de palavra: letra estende, nao-letra fecha a palavra
        { int lo=(b|0x20); if(lo>='a'&&lo<='z'){ word_h = word_h*0x100000001B3ULL + (uint64_t)lo; }
          else { if(word_h){ ppword_h=pword_h; pword_h=word_h; } word_h=0; } }
    }
    if(ENC) return enc.finish();
    return outbytes;
}

static std::vector<uint8_t> read_file(const char* p){ FILE* f=fopen(p,"rb"); if(!f){fprintf(stderr,"err %s\n",p);exit(1);} fseek(f,0,SEEK_END); long s=ftell(f); fseek(f,0,SEEK_SET); std::vector<uint8_t> v(s); if(s>0)fread(v.data(),1,s,f); fclose(f); return v; }
static void write_file(const char* p,const uint8_t* d,size_t n){ FILE* f=fopen(p,"wb"); if(!f){fprintf(stderr,"err %s\n",p);exit(1);} fwrite(d,1,n,f); fclose(f); }

int main(int argc,char** argv){
    init_9reinos(); init_stretch();
    if(argc<4){ fprintf(stderr,"capsula_cm (CM direto, 9 Reinos)\n  %s enc <in> <out.ccm>\n  %s dec <in.ccm> <out>\n",argv[0],argv[0]); return 1; }
    std::string cmd=argv[1];
    auto t0=std::chrono::steady_clock::now();
    if(cmd=="enc"){
        auto data=read_file(argv[2]);
        int NB = (argc>=5)? atoi(argv[4]) : 1; if(NB<1)NB=1; if(NB>64)NB=64;  // padrao 1=melhor taxa; >1 = mais rapido, taxa um pouco pior
        uint32_t total=(uint32_t)data.size();
        if(total<(uint32_t)NB) NB = total>0? (int)total : 1;
        std::vector<std::vector<uint8_t>> chunk(NB), comp(NB);
        std::vector<uint32_t> osz(NB);
        uint32_t per=total/(uint32_t)NB;
        for(int b=0;b<NB;b++){ uint32_t st=(uint32_t)b*per, en=(b==NB-1)?total:(uint32_t)(b+1)*per; chunk[b].assign(data.begin()+st,data.begin()+en); osz[b]=en-st; }
        std::vector<std::thread> th;
        for(int b=0;b<NB;b++) th.emplace_back([&,b]{ comp[b]=codec<true>(chunk[b],nullptr,0); });
        for(auto&t:th) t.join();
        std::vector<uint8_t> f={'C','C','M',4}; f.push_back((uint8_t)NB);
        for(int b=0;b<NB;b++){ uint32_t o=osz[b], c=(uint32_t)comp[b].size();
            f.push_back((o>>24)&255);f.push_back((o>>16)&255);f.push_back((o>>8)&255);f.push_back(o&255);
            f.push_back((c>>24)&255);f.push_back((c>>16)&255);f.push_back((c>>8)&255);f.push_back(c&255); }
        for(int b=0;b<NB;b++) f.insert(f.end(),comp[b].begin(),comp[b].end());
        write_file(argv[3],f.data(),f.size());
        double t=std::chrono::duration<double>(std::chrono::steady_clock::now()-t0).count();
        fprintf(stderr,"  ENC[ccm v4, %d blocos]: %zu -> %zu B (%.2f%%) %.2fs\n",NB,data.size(),f.size(),f.size()*100.0/data.size(),t);
    } else if(cmd=="dec"){
        auto f=read_file(argv[2]);
        if(f.size()<5||f[0]!='C'||f[1]!='C'||f[2]!='M'||f[3]!=4){ fprintf(stderr,"nao e .ccm v4\n"); return 1; }
        int NB=f[4]; size_t pos=5;
        std::vector<uint32_t> osz(NB), csz(NB);
        for(int b=0;b<NB;b++){
            osz[b]=((uint32_t)f[pos]<<24)|((uint32_t)f[pos+1]<<16)|((uint32_t)f[pos+2]<<8)|f[pos+3]; pos+=4;
            csz[b]=((uint32_t)f[pos]<<24)|((uint32_t)f[pos+1]<<16)|((uint32_t)f[pos+2]<<8)|f[pos+3]; pos+=4; }
        std::vector<std::vector<uint8_t>> blob(NB), out(NB);
        for(int b=0;b<NB;b++){ blob[b].assign(f.begin()+pos, f.begin()+pos+csz[b]); pos+=csz[b]; }
        std::vector<std::thread> th;
        for(int b=0;b<NB;b++) th.emplace_back([&,b]{ ArithDecoder dec(blob[b].data(),blob[b].size()); out[b]=codec<false>(blob[b],&dec,osz[b]); });
        for(auto&t:th) t.join();
        std::vector<uint8_t> result; for(int b=0;b<NB;b++) result.insert(result.end(),out[b].begin(),out[b].end());
        write_file(argv[3],result.data(),result.size());
        double t=std::chrono::duration<double>(std::chrono::steady_clock::now()-t0).count();
        fprintf(stderr,"  DEC[ccm v4, %d blocos]: %zu -> %zu B %.2fs\n",NB,f.size(),result.size(),t);
    }
    return 0;
}
