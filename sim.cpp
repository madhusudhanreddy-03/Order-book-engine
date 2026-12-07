#include <bits/stdc++.h>
#include "orderbook.h"
using namespace std;

const double warmup=300.0;
const double open_time=34200.0;
const long long start_price=3100;
const double safety=2.5;
const int capacity_margin=1000;
const long long money_per_dollar=10000;
const long long money_per_tick=money_per_dollar/ticks_per_rupee;
const long long money_per_half=money_per_tick/2;

struct Hist{
    vector<double>value;
    vector<double>cum;
};
struct LifeBucket{
    long long lo;
    long long hi;
    Hist life;
};
struct LifeCell{
    long long spread_lo;
    long long spread_hi;
    long long lo;
    long long hi;
    Hist life;
};
struct MoveCancel{
    bool toward;
    long long lo;
    long long hi;
    double wlo;
    double whi;
    double rate;
};
struct ReplaceWindow{
    double wlo;
    double whi;
    double prob=-1;
    Hist delay;
};
struct SegCell{
    long long spread_lo;
    long long spread_hi;
    long long lo;
    long long hi;
    double move_prob=-1;
    Hist move_life;
    Hist cancel_life;
};
struct React{
    bool toward;
    long long lo;
    long long hi;
    double wlo;
    double whi;
    double rate_move;
    double rate_cancel;
};
struct RateBucket{
    long long lo;
    long long hi;
    double rate=-1;
    Hist hist;
};
struct Params{
    double new_rate=-1;
    double aggressive_rate=-1;
    Hist placement;
    Hist new_size;
    Hist aggressive_size;
    Hist cancel_life;
    vector<LifeBucket>life_by_place;
    vector<RateBucket>new_by_spread;
    vector<RateBucket>aggressive_by_queue;
    vector<LifeCell>life_cells;
    double wide_emptied_share=-1;
    Hist placement_wide_emptied;
    Hist placement_wide_other;
    vector<MoveCancel>move_cancel;
    double burst_rate=-1;
    vector<RateBucket>burst_by_queue;
    Hist burst_length;
    Hist burst_gap;
    Hist burst_size_first;
    Hist burst_size_later;
    long long replace_near=-1;
    double replace_after_move=-1;
    vector<ReplaceWindow>replace_win[2];
    Hist replace_place[2];
    vector<SegCell>seg_cells;
    vector<LifeCell>move_place;
    vector<React>react;
    Hist react_place[2];
};
struct MMConfig{
    bool on=false;
    long long offset=0;
    long long size=100;
    double skew=0;
    bool retreat=false;
    long long limit=1000;
    bool patient=false;
    long long tol=0;
    double latency=0;
    long long rebate=0;
    long long take_fee=0;
};
struct Informed{
    double fraction=0;
    double sigma=0;
    bool sigma_set=false;
};
struct Diagnostic{
    bool split=false;
    bool keep_priority=false;
    bool first_v6=false;
    bool first_queue=false;
    bool react_off=false;
};
struct MMQuote{
    int id=0;
    long long price=0;
    int remaining=0;
};
struct MMFill{
    double t;
    int id;
    bool buy;
    long long price;
    int qty;
    long long mid2;
    int ahead;
    bool taker;
    long long later[3];
};
struct Agent{
    MMConfig cfg;
    string tag;
    double latency=0;
    bool fees=false;
    MMQuote bid;
    MMQuote ask;
    long long inv=0;
    long long cash=0;
    long long last_mid2=-1;
    long long spread2=0;
    long long bought=0;
    long long sold=0;
    long long max_inv=0;
    long long placed=0;
    long long cancels=0;
    long long modifies=0;
    long long taker_fills=0;
    long long peak2=0;
    long long drawdown2=0;
    long long profit2=0;
    long long passive_qty=0;
    long long taker_qty=0;
    long long peak_net=0;
    long long drawdown_net=0;
    long long next_second=1;
    long long other_fills=0;
    long long other_qty=0;
    long long other_taker=0;
    size_t marked[3]={0,0,0};
    vector<MMFill>fills;
    ofstream orders;
    ofstream pnl;
};
mt19937_64 background_rng;
mt19937_64 informed_rng;
mt19937_64 order_rng;
[[noreturn]] void fail(const string &msg){
    cerr<<"sim: "<<msg<<'\n';
    exit(1);
}
string fmt_half(long long h){
    long long m=h*5;
    string sign=m<0?"-":"";
    m=llabs(m);
    string frac=to_string(m%1000);
    while(frac.size()<3){
        frac='0'+frac;
    }
    return sign+to_string(m/1000)+'.'+frac;
}
string fmt_money(long long u){
    string sign=u<0?"-":"";
    u=llabs(u);
    string frac=to_string(u%money_per_dollar);
    while(frac.size()<4){
        frac='0'+frac;
    }
    return sign+to_string(u/money_per_dollar)+'.'+frac;
}
bool parse_money(const string &s,long long &v){
    size_t dot=s.find('.');
    string whole=s.substr(0,dot);
    string frac=dot==string::npos?"":s.substr(dot+1);
    if(whole.size()+frac.size()==0 or whole.size()>4 or frac.size()>4){
        return false;
    }
    for(char ch:whole+frac){
        if(!isdigit((unsigned char)ch)){
            return false;
        }
    }
    while(frac.size()<4){
        frac+='0';
    }
    v=stoll("0"+whole)*money_per_dollar+stoll(frac);
    return true;
}
bool parse_ll(const string &s,long long &v){
    size_t used=0;
    try{
        v=stoll(s,&used);
    }
    catch(...){
        return false;
    }
    return !s.empty() and used==s.size();
}
bool parse_double(const string &s,double &v){
    size_t used=0;
    try{
        v=stod(s,&used);
    }
    catch(...){
        return false;
    }
    return !s.empty() and used==s.size() and isfinite(v);
}
void read_mm(int argc,char**argv,MMConfig cfg[2],Informed &inf,Diagnostic &dg){
    const set<string>agent_keys={"offset","size","skew","skew_mode","limit","policy","tol","latency","rebate","take_fee"};
    set<string>seen;
    for(int i=5;i<argc;i++){
        string arg=argv[i];
        size_t eq=arg.find('=');
        if(eq==string::npos){
            fail("market maker arguments are key=value, got '"+arg+"'");
        }
        string full=arg.substr(0,eq);
        string value=arg.substr(eq+1);
        if(!seen.insert(full).second){
            fail("market maker argument '"+full+"' given twice");
        }
        bool second=full=="mm2" or full.compare(0,4,"mm2_")==0;
        string key=full=="mm2"?"mm":second?full.substr(4):full;
        if(second and full!="mm2" and !agent_keys.count(key)){
            fail("unknown argument '"+full+"' (the second market maker takes mm2=0|1 and mm2_ followed by offset size skew skew_mode limit policy tol latency rebate take_fee)");
        }
        MMConfig &c=cfg[second?1:0];
        long long n=0;
        double x=0;
        bool ok=false;
        if(key=="mm"){
            ok=parse_ll(value,n) and (n==0 or n==1);
            c.on=n==1;
        }
        else if(key=="offset"){
            ok=parse_ll(value,n) and n>=0 and n<=max_ticks;
            c.offset=n;
        }
        else if(key=="size"){
            ok=parse_ll(value,n) and n>=1 and n<=1000000000;
            c.size=n;
        }
        else if(key=="skew"){
            ok=parse_double(value,x) and x>=0 and x<=1000000;
            c.skew=x;
        }
        else if(key=="skew_mode"){
            ok=value=="improve" or value=="retreat";
            c.retreat=value=="retreat";
        }
        else if(key=="limit"){
            ok=parse_ll(value,n) and n>=0 and n<=1000000000;
            c.limit=n;
        }
        else if(key=="policy"){
            ok=value=="eager" or value=="patient";
            c.patient=value=="patient";
        }
        else if(key=="tol"){
            ok=parse_ll(value,n) and n>=0 and n<=max_ticks;
            c.tol=n;
        }
        else if(key=="latency"){
            ok=parse_double(value,x) and x>=0 and x<=1e9;
            c.latency=x;
        }
        else if(key=="rebate"){
            ok=parse_money(value,n) and n<=money_per_dollar;
            c.rebate=n;
        }
        else if(key=="take_fee"){
            ok=parse_money(value,n) and n<=money_per_dollar;
            c.take_fee=n;
        }
        else if(key=="informed"){
            ok=parse_double(value,x) and x>=0 and x<=1;
            inf.fraction=x;
        }
        else if(key=="sigma"){
            ok=parse_double(value,x) and x>=0 and x<=1000000;
            inf.sigma=x;
            inf.sigma_set=true;
        }
        else if(key=="move_mode"){
            ok=value=="modify" or value=="split";
            dg.split=value=="split";
        }
        else if(key=="same_price"){
            ok=value=="lose" or value=="keep";
            dg.keep_priority=value=="keep";
        }
        else if(key=="first_piece"){
            ok=value=="queue" or value=="v6";
            dg.first_v6=value=="v6";
            dg.first_queue=value=="queue";
        }
        else if(key=="move_react"){
            ok=value=="on" or value=="off";
            dg.react_off=value=="off";
        }
        else{
            fail("unknown argument '"+key+"' (known: mm offset size skew skew_mode limit policy tol latency rebate take_fee, mm2 and the same with mm2_ for a second market maker, informed sigma move_mode same_price first_piece move_react)");
        }
        if(!ok){
            fail("bad value '"+value+"' for argument '"+full+"'");
        }
    }
    if(inf.fraction>0 and !inf.sigma_set){
        fail("informed= needs sigma=<ticks per square root second>");
    }
    if(cfg[1].on and !cfg[0].on){
        fail("mm2=1 needs mm=1 (the second market maker comes with the first)");
    }
}
double uniform01(){
    return (background_rng()>>11)*(1.0/9007199254740992.0);
}
double informed_uniform(){
    return (informed_rng()>>11)*(1.0/9007199254740992.0);
}
double informed_normal(){
    double u=informed_uniform();
    double v=informed_uniform();
    return sqrt(-2*log(1.0-u))*cos(2*acos(-1.0)*v);
}
double exponential(double rate){
    if(rate<=0){
        return INFINITY;
    }
    return -log(1.0-uniform01())/rate;
}
double draw(const Hist &h){
    double x=uniform01()*h.cum.back();
    int i=upper_bound(h.cum.begin(),h.cum.end(),x)-h.cum.begin();
    if(i>=(int)h.cum.size()){
        i=h.cum.size()-1;
    }
    return h.value[i];
}
bool read_hist(istream &in,Hist &h,double min_value){
    int n=0;
    if(!(in>>n) or n<=0 or !h.value.empty()){
        return false;
    }
    double total=0;
    for(int i=0;i<n;i++){
        double v=0;
        double w=0;
        if(!(in>>v>>w) or v<min_value or w<0){
            return false;
        }
        total+=w;
        h.value.push_back(v);
        h.cum.push_back(total);
    }
    return total>0;
}
bool read_life_bucket(istream &in,Params &p){
    LifeBucket b;
    if(!(in>>b.lo>>b.hi) or b.lo>b.hi or !read_hist(in,b.life,0)){
        return false;
    }
    for(auto &x:p.life_by_place){
        if(b.lo<=x.hi and x.lo<=b.hi){
            return false;
        }
    }
    p.life_by_place.push_back(b);
    return true;
}
bool read_life_cell(istream &in,vector<LifeCell>&cells,double min_value){
    LifeCell c;
    if(!(in>>c.spread_lo>>c.spread_hi>>c.lo>>c.hi) or c.spread_lo>c.spread_hi or c.lo>c.hi or !read_hist(in,c.life,min_value)){
        return false;
    }
    for(auto &x:cells){
        if(c.spread_lo<=x.spread_hi and x.spread_lo<=c.spread_hi and c.lo<=x.hi and x.lo<=c.hi){
            return false;
        }
    }
    cells.push_back(c);
    return true;
}
SegCell *find_seg_cell(istream &in,vector<SegCell>&v){
    SegCell c;
    if(!(in>>c.spread_lo>>c.spread_hi>>c.lo>>c.hi) or c.spread_lo>c.spread_hi or c.lo>c.hi){
        return nullptr;
    }
    for(auto &x:v){
        if(x.spread_lo==c.spread_lo and x.spread_hi==c.spread_hi and x.lo==c.lo and x.hi==c.hi){
            return &x;
        }
        if(c.spread_lo<=x.spread_hi and x.spread_lo<=c.spread_hi and c.lo<=x.hi and x.lo<=c.hi){
            return nullptr;
        }
    }
    v.push_back(c);
    return &v.back();
}
bool read_seg_prob(istream &in,Params &p){
    SegCell *c=find_seg_cell(in,p.seg_cells);
    if(c==nullptr or c->move_prob>=0){
        return false;
    }
    return (bool)(in>>c->move_prob) and c->move_prob>=0 and c->move_prob<=1;
}
bool read_seg_life(istream &in,Params &p){
    string kind;
    if(!(in>>kind) or (kind!="move" and kind!="cancel")){
        return false;
    }
    SegCell *c=find_seg_cell(in,p.seg_cells);
    if(c==nullptr){
        return false;
    }
    return read_hist(in,kind=="move"?c->move_life:c->cancel_life,0);
}
bool read_react(istream &in,Params &p){
    string side;
    React r;
    if(!(in>>side>>r.lo>>r.hi>>r.wlo>>r.whi>>r.rate_move>>r.rate_cancel)){
        return false;
    }
    if((side!="toward" and side!="away") or r.lo>r.hi or !(r.wlo>=0) or !(r.whi>r.wlo) or !isfinite(r.whi)){
        return false;
    }
    if(!(r.rate_move>=0) or !isfinite(r.rate_move) or !(r.rate_cancel>=0) or !isfinite(r.rate_cancel)){
        return false;
    }
    r.toward=side=="toward";
    for(auto &x:p.react){
        if(x.toward==r.toward and r.lo<=x.hi and x.lo<=r.hi and r.wlo<x.whi and x.wlo<r.whi){
            return false;
        }
    }
    p.react.push_back(r);
    return true;
}
bool read_react_place(istream &in,Params &p){
    string side;
    if(!(in>>side) or (side!="toward" and side!="away")){
        return false;
    }
    return read_hist(in,p.react_place[side=="toward"?1:0],-max_ticks);
}
bool read_move_cancel(istream &in,Params &p){
    string side;
    MoveCancel c;
    if(!(in>>side>>c.lo>>c.hi>>c.wlo>>c.whi>>c.rate)){
        return false;
    }
    if((side!="toward" and side!="away") or c.lo>c.hi or !(c.wlo>=0) or !(c.whi>c.wlo) or !isfinite(c.whi) or !(c.rate>=0) or !isfinite(c.rate)){
        return false;
    }
    c.toward=side=="toward";
    for(auto &x:p.move_cancel){
        if(x.toward==c.toward and c.lo<=x.hi and x.lo<=c.hi and c.wlo<x.whi and x.wlo<c.whi){
            return false;
        }
    }
    p.move_cancel.push_back(c);
    return true;
}
bool read_share(istream &in,double &share){
    if(share>=0){
        return false;
    }
    return (bool)(in>>share) and share>=0 and share<=1;
}
const Hist &life_hist(const Params &p,long long spread,long long d){
    for(auto &c:p.life_cells){
        if(spread>=c.spread_lo and spread<=c.spread_hi and d>=c.lo and d<=c.hi){
            return c.life;
        }
    }
    for(auto &b:p.life_by_place){
        if(d>=b.lo and d<=b.hi){
            return b.life;
        }
    }
    return p.cancel_life;
}
const SegCell *seg_cell(const Params &p,long long spread,long long d){
    for(auto &c:p.seg_cells){
        if(spread>=c.spread_lo and spread<=c.spread_hi and d>=c.lo and d<=c.hi){
            return &c;
        }
    }
    return nullptr;
}
const Hist &move_hist(const Params &p,long long spread,long long d){
    for(auto &c:p.move_place){
        if(spread>=c.spread_lo and spread<=c.spread_hi and d>=c.lo and d<=c.hi){
            return c.life;
        }
    }
    return p.placement;
}
RateBucket *find_bucket(istream &in,vector<RateBucket>&v){
    long long lo=0;
    long long hi=0;
    if(!(in>>lo>>hi) or lo>hi){
        return nullptr;
    }
    for(auto &b:v){
        if(b.lo==lo and b.hi==hi){
            return &b;
        }
        if(lo<=b.hi and b.lo<=hi){
            return nullptr;
        }
    }
    v.push_back(RateBucket{lo,hi,-1,Hist{}});
    return &v.back();
}
bool read_bucket_rate(istream &in,vector<RateBucket>&v){
    RateBucket *b=find_bucket(in,v);
    if(b==nullptr or b->rate>=0){
        return false;
    }
    return (bool)(in>>b->rate) and b->rate>=0 and isfinite(b->rate);
}
bool read_bucket_hist(istream &in,vector<RateBucket>&v,double min_value){
    RateBucket *b=find_bucket(in,v);
    if(b==nullptr){
        return false;
    }
    return read_hist(in,b->hist,min_value);
}
const RateBucket *lookup(const vector<RateBucket>&v,long long x){
    for(auto &b:v){
        if(x>=b.lo and x<=b.hi){
            return &b;
        }
    }
    return nullptr;
}
bool read_rate(istream &in,double &rate){
    if(rate>=0){
        return false;
    }
    return (bool)(in>>rate) and rate>=0 and isfinite(rate);
}
int read_group(istream &in){
    string g;
    if(!(in>>g)){
        return -1;
    }
    return g=="after_move"?0:g=="other"?1:-1;
}
ReplaceWindow *find_window(istream &in,Params &p){
    int g=read_group(in);
    double wlo=0;
    double whi=0;
    if(g<0 or !(in>>wlo>>whi) or !(wlo>=0) or !(whi>wlo) or !isfinite(whi)){
        return nullptr;
    }
    for(auto &w:p.replace_win[g]){
        if(w.wlo==wlo and w.whi==whi){
            return &w;
        }
        if(wlo<w.whi and w.wlo<whi){
            return nullptr;
        }
    }
    p.replace_win[g].push_back(ReplaceWindow{wlo,whi,-1,Hist{}});
    return &p.replace_win[g].back();
}
bool read_replace_prob(istream &in,Params &p){
    ReplaceWindow *w=find_window(in,p);
    if(w==nullptr or w->prob>=0){
        return false;
    }
    return (bool)(in>>w->prob) and w->prob>=0 and w->prob<=1;
}
bool read_replace_delay(istream &in,Params &p){
    ReplaceWindow *w=find_window(in,p);
    return w!=nullptr and read_hist(in,w->delay,0);
}
bool read_replace_place(istream &in,Params &p){
    int g=read_group(in);
    return g>=0 and read_hist(in,p.replace_place[g],-max_ticks);
}
Params read_params(const string &path){
    ifstream in(path);
    if(!in){
        fail("cannot open parameter file "+path);
    }
    Params p;
    string name;
    while(in>>name){
        bool ok=false;
        if(name=="new_rate"){
            ok=read_rate(in,p.new_rate);
        }
        else if(name=="aggressive_rate"){
            ok=read_rate(in,p.aggressive_rate);
        }
        else if(name=="placement"){
            ok=read_hist(in,p.placement,-max_ticks);
        }
        else if(name=="new_size"){
            ok=read_hist(in,p.new_size,1);
        }
        else if(name=="aggressive_size"){
            ok=read_hist(in,p.aggressive_size,1);
        }
        else if(name=="cancel_life"){
            ok=read_hist(in,p.cancel_life,0);
        }
        else if(name=="cancel_life_place"){
            ok=read_life_bucket(in,p);
        }
        else if(name=="cancel_life_cell"){
            ok=read_life_cell(in,p.life_cells,0);
        }
        else if(name=="wide_emptied_share"){
            ok=read_share(in,p.wide_emptied_share);
        }
        else if(name=="placement_wide_emptied"){
            ok=read_hist(in,p.placement_wide_emptied,-max_ticks);
        }
        else if(name=="placement_wide_other"){
            ok=read_hist(in,p.placement_wide_other,-max_ticks);
        }
        else if(name=="move_cancel"){
            ok=read_move_cancel(in,p);
        }
        else if(name=="new_rate_spread"){
            ok=read_bucket_rate(in,p.new_by_spread);
        }
        else if(name=="placement_spread"){
            ok=read_bucket_hist(in,p.new_by_spread,-max_ticks);
        }
        else if(name=="aggressive_rate_queue"){
            ok=read_bucket_rate(in,p.aggressive_by_queue);
        }
        else if(name=="aggressive_size_queue"){
            ok=read_bucket_hist(in,p.aggressive_by_queue,1);
        }
        else if(name=="burst_rate"){
            ok=read_rate(in,p.burst_rate);
        }
        else if(name=="burst_rate_queue"){
            ok=read_bucket_rate(in,p.burst_by_queue);
        }
        else if(name=="burst_length"){
            ok=read_hist(in,p.burst_length,1);
        }
        else if(name=="burst_gap"){
            ok=read_hist(in,p.burst_gap,0);
        }
        else if(name=="burst_size_first"){
            ok=read_hist(in,p.burst_size_first,1);
        }
        else if(name=="burst_size_later"){
            ok=read_hist(in,p.burst_size_later,1);
        }
        else if(name=="burst_size_first_queue"){
            ok=read_bucket_hist(in,p.burst_by_queue,1);
        }
        else if(name=="replace_near"){
            ok=p.replace_near<0 and (bool)(in>>p.replace_near) and p.replace_near>=0 and p.replace_near<=max_ticks;
        }
        else if(name=="replace_after_move"){
            ok=read_rate(in,p.replace_after_move);
        }
        else if(name=="replace_prob"){
            ok=read_replace_prob(in,p);
        }
        else if(name=="replace_delay"){
            ok=read_replace_delay(in,p);
        }
        else if(name=="replace_place"){
            ok=read_replace_place(in,p);
        }
        else if(name=="segment_move_prob"){
            ok=read_seg_prob(in,p);
        }
        else if(name=="segment_life"){
            ok=read_seg_life(in,p);
        }
        else if(name=="move_place"){
            ok=read_life_cell(in,p.move_place,-max_ticks);
        }
        else if(name=="react"){
            ok=read_react(in,p);
        }
        else if(name=="react_place"){
            ok=read_react_place(in,p);
        }
        else{
            fail("unknown parameter '"+name+"' in "+path);
        }
        if(!ok){
            fail("bad or repeated value for '"+name+"' in "+path);
        }
    }
    if(p.new_rate<0 or p.aggressive_rate<0 or p.placement.value.empty() or p.new_size.value.empty() or p.aggressive_size.value.empty() or p.cancel_life.value.empty()){
        fail("missing parameter in "+path+" (need new_rate, aggressive_rate, placement, new_size, aggressive_size, cancel_life)");
    }
    int wide_parts=(p.wide_emptied_share>=0)+(!p.placement_wide_emptied.value.empty())+(!p.placement_wide_other.value.empty());
    if(wide_parts!=0 and wide_parts!=3){
        fail("need all or none of wide_emptied_share, placement_wide_emptied, placement_wide_other in "+path);
    }
    int burst_parts=(p.burst_rate>=0)+(!p.burst_length.value.empty())+(!p.burst_gap.value.empty())+(!p.burst_size_first.value.empty())+(!p.burst_size_later.value.empty());
    if((burst_parts!=0 and burst_parts!=5) or (burst_parts==0 and !p.burst_by_queue.empty())){
        fail("need all or none of burst_rate, burst_length, burst_gap, burst_size_first, burst_size_later (burst_rate_queue only with them) in "+path);
    }
    for(auto &b:p.burst_by_queue){
        if(b.rate<0){
            fail("burst_size_first_queue "+to_string(b.lo)+" "+to_string(b.hi)+" has no burst_rate_queue in "+path);
        }
    }
    bool replace_any=p.replace_near>=0 or p.replace_after_move>=0;
    for(int g=0;g<2;g++){
        replace_any=replace_any or !p.replace_win[g].empty() or !p.replace_place[g].value.empty();
    }
    if(replace_any){
        if(p.replace_near<0 or p.replace_after_move<0){
            fail("re-placement needs replace_near and replace_after_move in "+path);
        }
        const char *groups[2]={"after_move","other"};
        for(int g=0;g<2;g++){
            double total=0;
            for(auto &w:p.replace_win[g]){
                if(w.prob<0 or (w.prob>0 and w.delay.value.empty())){
                    fail(string("replace window ")+groups[g]+" needs replace_prob, and replace_delay if the probability is above 0, in "+path);
                }
                total+=w.prob;
            }
            if(total>1+1e-9 or (total>0 and p.replace_place[g].value.empty())){
                fail(string("replace probabilities for ")+groups[g]+" add up to more than 1, or replace_place is missing, in "+path);
            }
            sort(p.replace_win[g].begin(),p.replace_win[g].end(),[](const ReplaceWindow &a,const ReplaceWindow &b){
                return a.wlo<b.wlo;
            });
        }
    }
    bool v8=!p.seg_cells.empty();
    if(!v8 and (!p.move_place.empty() or !p.react.empty() or !p.react_place[0].value.empty() or !p.react_place[1].value.empty())){
        fail("move_place, react and react_place need the segment lines in "+path);
    }
    if(v8){
        if(replace_any or !p.move_cancel.empty()){
            fail("segment lines cannot be combined with move_cancel or re-placement lines in "+path);
        }
        if(p.move_place.empty()){
            fail("segment lines need move_place in "+path);
        }
        for(auto &c:p.seg_cells){
            if(c.move_prob<0 or (c.move_prob>0 and c.move_life.value.empty()) or (c.move_prob<1 and c.cancel_life.value.empty())){
                fail("segment cell "+to_string(c.spread_lo)+" "+to_string(c.spread_hi)+" "+to_string(c.lo)+" "+to_string(c.hi)+" needs segment_move_prob and the segment_life lines of the kinds it can draw in "+path);
            }
        }
        for(auto &r:p.react){
            if(r.rate_move>0 and p.react_place[r.toward?1:0].value.empty()){
                fail(string("react ")+(r.toward?"toward":"away")+" has extra moves but no react_place in "+path);
            }
        }
        sort(p.react.begin(),p.react.end(),[](const React &a,const React &b){
            return make_tuple(a.toward,a.lo,a.wlo)<make_tuple(b.toward,b.lo,b.wlo);
        });
    }
    sort(p.move_cancel.begin(),p.move_cancel.end(),[](const MoveCancel &a,const MoveCancel &b){
        return make_tuple(a.toward,a.lo,a.wlo)<make_tuple(b.toward,b.lo,b.wlo);
    });
    for(auto &b:p.new_by_spread){
        if(b.rate<0){
            fail("placement_spread "+to_string(b.lo)+" "+to_string(b.hi)+" has no new_rate_spread in "+path);
        }
    }
    for(auto &b:p.aggressive_by_queue){
        if(b.rate<0){
            fail("aggressive_size_queue "+to_string(b.lo)+" "+to_string(b.hi)+" has no aggressive_rate_queue in "+path);
        }
    }
    return p;
}
int main(int argc,char**argv){
    if(argc<5){
        cerr<<"usage: sim <params file> <seed> <seconds> <out prefix> [mm=1 offset=0 size=100 skew=0 skew_mode=improve|retreat limit=1000 policy=eager|patient tol=0 latency=0 rebate=0 take_fee=0] [mm2=1 mm2_offset=0 ... mm2_take_fee=0: a second market maker, same options] [informed=0 sigma=<ticks per sqrt s>] [diagnostics: move_mode=modify|split same_price=lose|keep first_piece=queue|v6 move_react=on|off]\n";
        return 1;
    }
    Params p=read_params(argv[1]);
    string seed_str=argv[2];
    string seconds_str=argv[3];
    string prefix=argv[4];
    unsigned long long seed=0;
    double seconds=0;
    size_t used=0;
    try{
        seed=stoull(seed_str,&used);
    }
    catch(...){
        used=0;
    }
    if(used!=seed_str.size() or seed_str.empty() or !isdigit((unsigned char)seed_str[0])){
        fail("seed must be a non-negative integer, got '"+seed_str+"'");
    }
    try{
        seconds=stod(seconds_str,&used);
    }
    catch(...){
        used=0;
    }
    if(used!=seconds_str.size() or !(seconds>0) or !isfinite(seconds)){
        fail("seconds must be a positive number, got '"+seconds_str+"'");
    }
    Informed inf;
    Diagnostic dg;
    MMConfig cfg[2];
    read_mm(argc,argv,cfg,inf,dg);
    int agents=cfg[0].on+cfg[1].on;
    int all_mm=(1<<agents)-1;
    if((dg.split or dg.keep_priority or dg.react_off) and p.seg_cells.empty()){
        fail("move_mode=split, same_price=keep and move_react=off need a parameter file with segment lines (v8), not "+string(argv[1]));
    }
    bool queue_sizes=false;
    for(auto &b:p.burst_by_queue){
        queue_sizes=queue_sizes or !b.hist.value.empty();
    }
    if(dg.first_queue and !queue_sizes){
        fail("first_piece=queue needs burst_size_first_queue lines in "+string(argv[1]));
    }
    if(dg.react_off){
        p.react.clear();
    }
    background_rng.seed(seed);
    seed_seq informed_seed{(unsigned)(seed&0xffffffffULL),(unsigned)(seed>>32),0x696e66u};
    informed_rng.seed(informed_seed);
    seed_seq order_seed{(unsigned)(seed&0xffffffffULL),(unsigned)(seed>>32),0x6d6d32u};
    order_rng.seed(order_seed);
    double end_time=warmup+seconds;
    double expected=(p.new_rate+p.aggressive_rate)*end_time;
    double factor=agents==2?3*safety:agents==1?2*safety:safety;
    if(expected*factor+capacity_margin>INT_MAX/4){
        fail("expected number of orders is too large for the order book");
    }
    int capacity=(int)ceil(expected*factor)+capacity_margin;
    size_t max_trades=2*(size_t)capacity;
    OrderBook ob(capacity,capacity,max_trades);
    vector<int>remaining(capacity+1,0);
    vector<long long>order_price(capacity+1,0);
    vector<char>order_buy(capacity+1,0);
    int resting=0;
    ofstream orders(prefix+"_orders.txt",ios::binary);
    ofstream trades(prefix+"_trades.txt",ios::binary);
    ofstream messages(prefix+"_message.csv",ios::binary);
    if(!orders or !trades or !messages){
        fail("cannot create output files with prefix "+prefix);
    }
    messages<<fixed<<setprecision(9);
    vector<long long>msg_id(capacity+1,0);
    long long next_msg=(long long)capacity+1;
    auto message=[&](double stamp,int type,int id,int size,long long price,bool buy){
        messages<<stamp<<','<<type<<','<<(msg_id[id]!=0?msg_id[id]:id)<<','<<size<<','<<price*100<<','<<(buy?1:-1)<<'\n';
    };
    priority_queue<pair<double,int>,vector<pair<double,int>>,greater<pair<double,int>>>cancels;
    double next_new=INFINITY;
    double next_aggressive=INFINITY;
    double rate_buy=0;
    double rate_sell=0;
    auto opposite_queue=[&](bool buy){
        if(buy){
            long long ask=ob.best_ask();
            return ask==OrderBook::none?0LL:ob.quantity_at(Side::Sell,ask);
        }
        long long bid=ob.best_bid();
        return bid==OrderBook::none?0LL:ob.quantity_at(Side::Buy,bid);
    };
    bool bursts=p.burst_rate>=0;
    auto queue_rate=[&](long long q){
        const RateBucket *b=lookup(bursts?p.burst_by_queue:p.aggressive_by_queue,q);
        if(b==nullptr){
            return (bursts?p.burst_rate:p.aggressive_rate)/2;
        }
        return b->rate;
    };
    auto current_spread=[&](){
        long long bid=ob.best_bid();
        long long ask=ob.best_ask();
        long long spread=max_ticks;
        if(bid!=OrderBook::none and ask!=OrderBook::none){
            spread=max(1LL,ask-bid);
        }
        return spread;
    };
    auto spread_bucket=[&](){
        return lookup(p.new_by_spread,current_spread());
    };
    bool wide_model=p.wide_emptied_share>=0;
    int emptied=0;
    auto track=[&](long long b0,long long a0){
        long long b1=ob.best_bid();
        long long a1=ob.best_ask();
        if(current_spread()<2){
            emptied=0;
        }
        else if(b0!=OrderBook::none and (b1==OrderBook::none or b1<b0)){
            emptied=1;
        }
        else if(a0!=OrderBook::none and (a1==OrderBook::none or a1>a0)){
            emptied=-1;
        }
    };
    auto redraw=[&](double now){
        const RateBucket *b=spread_bucket();
        double rate_new=p.new_rate;
        if(b!=nullptr){
            rate_new=b->rate;
        }
        rate_buy=queue_rate(opposite_queue(true));
        rate_sell=queue_rate(opposite_queue(false));
        next_new=now+exponential(rate_new);
        next_aggressive=now+exponential(rate_buy+rate_sell);
    };
    redraw(0);
    vector<int>live;
    vector<int>live_pos(capacity+1,-1);
    auto live_add=[&](int id){
        live_pos[id]=live.size();
        live.push_back(id);
    };
    auto live_remove=[&](int id){
        int i=live_pos[id];
        int last=live.back();
        live[i]=last;
        live_pos[last]=i;
        live.pop_back();
        live_pos[id]=-1;
    };
    priority_queue<tuple<double,int,long long,int,long long>,vector<tuple<double,int,long long,int,long long>>,greater<tuple<double,int,long long,int,long long>>>extra;
    bool v8=!p.seg_cells.empty();
    vector<long long>serial(capacity+1,0);
    priority_queue<tuple<double,int,long long,int>,vector<tuple<double,int,long long,int>>,greater<tuple<double,int,long long,int>>>segs;
    long long seg_moves=0;
    long long seg_cancels=0;
    long long react_moves=0;
    priority_queue<double,vector<double>,greater<double>>splits;
    long long split_moves=0;
    long long moves_to_best=0;
    long long same_price_moves=0;
    long long last_mid=-1;
    double last_move_t=-INFINITY;
    long long moves=0;
    long long examined=0;
    long long extra_scheduled=0;
    long long extra_cancels=0;
    auto check_move=[&](double now){
        long long bid=ob.best_bid();
        long long ask=ob.best_ask();
        if(bid==OrderBook::none or ask==OrderBook::none or ask-bid!=1){
            return;
        }
        long long m=bid+ask;
        if(last_mid!=-1 and m!=last_mid){
            moves++;
            last_move_t=now;
            bool up=m>last_mid;
            for(int i=0;i<(int)live.size() and (!p.move_cancel.empty() or !p.react.empty());i++){
                int id=live[i];
                bool buy=order_buy[id];
                bool toward=up?!buy:buy;
                long long d=buy?bid-order_price[id]:order_price[id]-ask;
                examined++;
                for(auto &c:p.move_cancel){
                    if(c.toward!=toward or d<c.lo or d>c.hi or c.rate<=0){
                        continue;
                    }
                    double prob=1-exp(-c.rate*(c.whi-c.wlo));
                    if(uniform01()<prob){
                        extra.push({now+c.wlo-log(1-uniform01()*prob)/c.rate,id,moves,0,0LL});
                        extra_scheduled++;
                        break;
                    }
                }
                for(auto &c:p.react){
                    double rate=c.rate_move+c.rate_cancel;
                    if(c.toward!=toward or d<c.lo or d>c.hi or rate<=0){
                        continue;
                    }
                    double prob=1-exp(-rate*(c.whi-c.wlo));
                    if(uniform01()<prob){
                        int kind=uniform01()*rate<c.rate_move?(toward?2:1):0;
                        extra.push({now+c.wlo-log(1-uniform01()*prob)/rate,id,moves,kind,serial[id]});
                        extra_scheduled++;
                        break;
                    }
                }
            }
        }
        last_mid=m;
    };
    priority_queue<tuple<double,long long,int,int>,vector<tuple<double,long long,int,int>>,greater<tuple<double,long long,int,int>>>pieces;
    long long piece_seq=0;
    long long parents=0;
    long long pieces_sent=0;
    long long pieces_skipped=0;
    bool informing=inf.fraction>0;
    bool true_started=false;
    double true_price=0;
    double true_t=0;
    double true_gap_sum=0;
    long long informed_seen=0;
    long long informed_orders=0;
    long long informed_flipped=0;
    long long informed_ties=0;
    auto informed_side=[&](double now,long long b,long long a,bool buy){
        double z=informed_normal();
        double u=informed_uniform();
        if(b==OrderBook::none or a==OrderBook::none){
            return buy;
        }
        double mid=(b+a)/2.0;
        if(!true_started){
            true_started=true;
            true_price=mid;
        }
        else{
            true_price+=inf.sigma*sqrt(now-true_t)*z;
        }
        true_t=now;
        informed_seen++;
        true_gap_sum+=fabs(true_price-mid);
        if(u>=inf.fraction){
            return buy;
        }
        informed_orders++;
        if(true_price==mid){
            informed_ties++;
            return buy;
        }
        bool side=true_price>mid;
        if(side!=buy){
            informed_flipped++;
        }
        return side;
    };
    bool replacing=p.replace_near>=0;
    priority_queue<tuple<double,long long,int,int,int>,vector<tuple<double,long long,int,int,int>>,greater<tuple<double,long long,int,int,int>>>replaces;
    long long replace_seq=0;
    long long replace_scheduled=0;
    long long replace_placed=0;
    auto schedule_replace=[&](double now,int id,long long b0,long long a0){
        bool buy=order_buy[id];
        long long best=buy?b0:a0;
        if(best==OrderBook::none){
            return;
        }
        long long d=buy?best-order_price[id]:order_price[id]-best;
        if(d<0 or d>p.replace_near){
            return;
        }
        int g=now-last_move_t<=p.replace_after_move?0:1;
        double u=uniform01();
        for(auto &w:p.replace_win[g]){
            if(u<w.prob){
                replaces.push({now+draw(w.delay),replace_seq++,buy,remaining[id],g});
                replace_scheduled++;
                return;
            }
            u-=w.prob;
        }
    };
    int next_id=1;
    long long cancel_commands=0;
    long long limit_orders=0;
    long long moved_to_best=0;
    const double horizon[3]={1,10,60};
    Agent ag[2];
    for(int k=0;k<agents;k++){
        Agent &m=ag[k];
        m.cfg=cfg[k];
        m.tag=k==0?"mm":"mm2";
        m.latency=m.cfg.latency/1000;
        m.fees=m.cfg.rebate>0 or m.cfg.take_fee>0;
        m.orders.open(prefix+"_"+m.tag+"_orders.csv",ios::binary);
        m.pnl.open(prefix+"_"+m.tag+"_pnl.csv",ios::binary);
        if(!m.orders or !m.pnl){
            fail("cannot create market maker output files with prefix "+prefix);
        }
        m.orders<<fixed<<setprecision(9)<<"time,order_id,side,price,qty,ahead\n";
        m.pnl<<fixed<<setprecision(9)<<"time,cash,inventory,mid,profit"<<(m.fees?",gross_profit,rebates,fees":"")<<"\n";
    }
    vector<char>is_mm(agents>0?capacity+1:0,0);
    vector<int>mm_ahead(agents>0?capacity+1:0,0);
    long long whole_seconds=(long long)floor(seconds);
    long long cross_trades=0;
    long long cross_qty=0;
    long long order_draws=0;
    long long order_second_first=0;
    priority_queue<tuple<double,long long,int,long long,long long>,vector<tuple<double,long long,int,long long,long long>>,greater<tuple<double,long long,int,long long,long long>>>pending;
    long long trigger_seq=0;
    bool draining=false;
    auto stamp_of=[&](double t){
        return open_time+(t-warmup);
    };
    auto quotes_of=[&](const Agent &m){
        return (m.bid.id!=0)+(m.ask.id!=0);
    };
    auto mm_resting=[&](){
        int n=0;
        for(int k=0;k<agents;k++){
            n+=quotes_of(ag[k]);
        }
        return n;
    };
    auto ex_bid=[&](const Agent &m){
        long long b=ob.best_bid();
        if(b==OrderBook::none or m.bid.id==0 or m.bid.price!=b or ob.orders_at(Side::Buy,b)>1){
            return b;
        }
        return ob.best_bid_below(b);
    };
    auto ex_ask=[&](const Agent &m){
        long long a=ob.best_ask();
        if(a==OrderBook::none or m.ask.id==0 or m.ask.price!=a or ob.orders_at(Side::Sell,a)>1){
            return a;
        }
        return ob.best_ask_above(a);
    };
    auto ref_mid2=[&](Agent &m){
        long long b=ex_bid(m);
        long long a=ex_ask(m);
        if(b!=OrderBook::none and a!=OrderBook::none){
            m.last_mid2=b+a;
        }
        return m.last_mid2;
    };
    auto pnl_row=[&](Agent &m,double t){
        long long mid=max(0LL,ref_mid2(m));
        m.profit2=2*m.cash+m.inv*mid;
        m.peak2=max(m.peak2,m.profit2);
        m.drawdown2=max(m.drawdown2,m.peak2-m.profit2);
        if(!m.fees){
            m.pnl<<stamp_of(t)<<','<<fmt_half(2*m.cash)<<','<<m.inv<<','<<fmt_half(mid)<<','<<fmt_half(m.profit2)<<'\n';
            return;
        }
        long long rebates=m.cfg.rebate*m.passive_qty;
        long long paid=m.cfg.take_fee*m.taker_qty;
        long long gross=m.profit2*money_per_half;
        long long net=gross+rebates-paid;
        m.peak_net=max(m.peak_net,net);
        m.drawdown_net=max(m.drawdown_net,m.peak_net-net);
        m.pnl<<stamp_of(t)<<','<<fmt_money(m.cash*money_per_tick+rebates-paid)<<','<<m.inv<<','<<fmt_half(mid)<<','<<fmt_money(net)<<','<<fmt_money(gross)<<','<<fmt_money(rebates)<<','<<fmt_money(paid)<<'\n';
    };
    auto advance=[&](double now,bool inclusive){
        for(int k=0;k<agents;k++){
            Agent &m=ag[k];
            for(int h=0;h<3;h++){
                while(m.marked[h]<m.fills.size()){
                    double due=m.fills[m.marked[h]].t+horizon[h];
                    if(due>now or (due==now and !inclusive)){
                        break;
                    }
                    m.fills[m.marked[h]].later[h]=ref_mid2(m);
                    m.marked[h]++;
                }
            }
            while(m.next_second<=whole_seconds){
                double due=warmup+m.next_second;
                if(due>now or (due==now and !inclusive)){
                    break;
                }
                pnl_row(m,due);
                m.next_second++;
            }
        }
    };
    auto mm_fill=[&](Agent &m,double t,int id,bool buy,long long price,int qty,long long mid2,bool taker){
        if(buy){
            m.inv+=qty;
            m.cash-=price*qty;
            m.bought+=qty;
            m.spread2+=(mid2-2*price)*qty;
        }
        else{
            m.inv-=qty;
            m.cash+=price*qty;
            m.sold+=qty;
            m.spread2+=(2*price-mid2)*qty;
        }
        m.max_inv=max(m.max_inv,llabs(m.inv));
        if(taker){
            m.taker_fills++;
            m.taker_qty+=qty;
        }
        else{
            m.passive_qty+=qty;
        }
        MMFill f;
        f.t=t;
        f.id=id;
        f.buy=buy;
        f.price=price;
        f.qty=qty;
        f.mid2=mid2;
        f.ahead=mm_ahead[id];
        f.taker=taker;
        for(int h=0;h<3;h++){
            f.later[h]=-1;
        }
        m.fills.push_back(f);
    };
    auto mm_maker_fill=[&](Agent &m,double t,int rid,long long price,int qty,long long mid2){
        bool buy=rid==m.bid.id;
        MMQuote &q=buy?m.bid:m.ask;
        if(q.id!=rid){
            fail("trade against unknown market maker order #"+to_string(rid));
        }
        q.remaining-=qty;
        if(q.remaining==0){
            q=MMQuote{};
        }
        mm_fill(m,t,rid,buy,price,qty,mid2,false);
    };
    auto mm_cancel=[&](Agent &m,double t,MMQuote &q,bool buy){
        orders<<"CANCEL "<<q.id<<'\n';
        if(!ob.cancel(q.id)){
            fail("market maker cancel of order #"+to_string(q.id)+" failed");
        }
        message(stamp_of(t),3,q.id,q.remaining,q.price,buy);
        m.cancels++;
        q=MMQuote{};
    };
    auto mm_reduce=[&](Agent &m,double t,MMQuote &q,bool buy,int qty){
        orders<<"MODIFY "<<q.id<<' '<<qty<<' '<<formatPrice(q.price)<<'\n';
        if(ob.modify(q.id,qty,q.price)!=ModifyResult::ok){
            fail("market maker modify of order #"+to_string(q.id)+" failed");
        }
        message(stamp_of(t),2,q.id,q.remaining-qty,q.price,buy);
        q.remaining=qty;
        m.modifies++;
    };
    auto mm_place=[&](int k,double t,MMQuote &q,bool buy,long long price,int qty,long long mid2){
        Agent &m=ag[k];
        if(next_id>capacity){
            fail("market maker order #"+to_string(next_id)+" would exceed the order book capacity of "+to_string(capacity)+" orders");
        }
        if(ob.trades().size()+resting+(mm_resting()-quotes_of(m))+1>max_trades){
            fail("the next market maker order could exceed the trade capacity of "+to_string(max_trades)+" trades");
        }
        Order o;
        o.id=next_id;
        o.side=buy?Side::Buy:Side::Sell;
        o.price=price;
        o.quantity=qty;
        next_id++;
        is_mm[o.id]=k+1;
        mm_ahead[o.id]=ob.orders_at(o.side,price);
        double stamp=stamp_of(t);
        orders<<(buy?"BUY ":"SELL ")<<qty<<' '<<formatPrice(price)<<'\n';
        m.orders<<stamp<<','<<o.id<<','<<(buy?"BUY":"SELL")<<','<<formatPrice(price)<<','<<qty<<','<<mm_ahead[o.id]<<'\n';
        m.placed++;
        long long other_mid2[2]={0,0};
        for(int j=0;j<agents;j++){
            if(j!=k and quotes_of(ag[j])>0){
                other_mid2[j]=ref_mid2(ag[j]);
            }
        }
        size_t before=ob.trades().size();
        if(ob.add(o,false,0)!=AddResult::ok){
            fail("the engine rejected market maker order #"+to_string(o.id));
        }
        const vector<Trade>&tr=ob.trades();
        int filled=0;
        int hit=0;
        for(size_t i=before;i<tr.size();i++){
            const Trade &x=tr[i];
            int rid=buy?x.sellOrderId:x.buyOrderId;
            if(is_mm[rid]==k+1){
                fail("market maker order #"+to_string(o.id)+" traded with its own order #"+to_string(rid));
            }
            filled+=x.quantity;
            if(is_mm[rid]!=0){
                hit|=1<<(is_mm[rid]-1);
                Agent &r=ag[is_mm[rid]-1];
                mm_maker_fill(r,t,rid,x.price,x.quantity,other_mid2[is_mm[rid]-1]);
                r.other_fills++;
                r.other_qty+=x.quantity;
                m.other_fills++;
                m.other_qty+=x.quantity;
                m.other_taker++;
                cross_trades++;
                cross_qty+=x.quantity;
            }
            else{
                remaining[rid]-=x.quantity;
                if(remaining[rid]==0){
                    resting--;
                    live_remove(rid);
                }
            }
            trades<<"TRADE buy #"<<x.buyOrderId<<" sell #"<<x.sellOrderId<<" "<<x.quantity<<" @ "<<formatPrice(x.price)<<'\n';
            message(stamp,4,rid,x.quantity,x.price,!buy);
            mm_fill(m,t,o.id,buy,x.price,x.quantity,mid2,true);
        }
        if(qty>filled){
            q.id=o.id;
            q.price=price;
            q.remaining=qty-filled;
            message(stamp,1,o.id,q.remaining,price,buy);
        }
        return filled>0?hit|1<<k:0;
    };
    auto keep_quote=[&](const Agent &m,const MMQuote &q,long long target,bool buy){
        if(q.id==0 or target==OrderBook::none){
            return false;
        }
        if(!m.cfg.patient){
            return q.price==target;
        }
        long long worse=buy?target-q.price:q.price-target;
        return worse>=0 and worse<=m.cfg.tol;
    };
    function<void(double,int)>mm_trigger;
    auto mm_requote=[&](int k,double t,long long b,long long a){
        Agent &m=ag[k];
        long long tb=OrderBook::none;
        long long ta=OrderBook::none;
        int qb=0;
        int qa=0;
        if(b!=OrderBook::none and a!=OrderBook::none){
            long long shift=llround(m.cfg.skew*(double)m.inv/(double)m.cfg.size);
            long long bid_shift=m.cfg.retreat?max(shift,0LL):shift;
            long long ask_shift=m.cfg.retreat?min(shift,0LL):shift;
            tb=min(b-m.cfg.offset-bid_shift,a-1);
            ta=max(a+m.cfg.offset-ask_shift,b+1);
            qb=(int)min(m.cfg.size,m.cfg.limit-m.inv);
            qa=(int)min(m.cfg.size,m.cfg.limit+m.inv);
            if(tb<1 or qb<=0){
                tb=OrderBook::none;
            }
            if(ta>max_ticks or qa<=0){
                ta=OrderBook::none;
            }
        }
        bool keep_bid=keep_quote(m,m.bid,tb,true);
        bool keep_ask=keep_quote(m,m.ask,ta,false);
        long long b0=ob.best_bid();
        long long a0=ob.best_ask();
        long long mid2=ref_mid2(m);
        bool changed=false;
        int who=0;
        if(m.bid.id!=0 and !keep_bid){
            mm_cancel(m,t,m.bid,true);
            changed=true;
        }
        if(m.ask.id!=0 and !keep_ask){
            mm_cancel(m,t,m.ask,false);
            changed=true;
        }
        if(keep_bid and m.bid.remaining>qb){
            mm_reduce(m,t,m.bid,true,qb);
            changed=true;
        }
        if(keep_ask and m.ask.remaining>qa){
            mm_reduce(m,t,m.ask,false,qa);
            changed=true;
        }
        if(tb!=OrderBook::none and m.bid.id==0){
            who|=mm_place(k,t,m.bid,true,tb,qb,mid2);
            changed=true;
        }
        if(ta!=OrderBook::none and m.ask.id==0){
            who|=mm_place(k,t,m.ask,false,ta,qa,mid2);
            changed=true;
        }
        if(changed){
            track(b0,a0);
        }
        if(who!=0){
            mm_trigger(t,who);
        }
    };
    auto drain=[&](double now){
        draining=true;
        long long cascade=0;
        while(!pending.empty() and get<0>(pending.top())<=now){
            auto e=pending.top();
            pending.pop();
            if(++cascade>1000000){
                fail("the market makers kept reacting to each other at time "+to_string(now)+" without settling");
            }
            int k=get<2>(e);
            if(ag[k].latency==0){
                mm_requote(k,get<0>(e),ex_bid(ag[k]),ex_ask(ag[k]));
            }
            else{
                mm_requote(k,get<0>(e),get<3>(e),get<4>(e));
            }
        }
        draining=false;
    };
    mm_trigger=[&](double t,int who){
        if(agents==0 or t<warmup){
            return;
        }
        int first=0;
        if(who==3 and ag[0].latency==ag[1].latency){
            first=(int)(order_rng()>>63);
            order_draws++;
            order_second_first+=first;
        }
        for(int i=0;i<agents;i++){
            int k=(first+i)%agents;
            if(who>>k&1){
                pending.push({t+ag[k].latency,trigger_seq++,k,ex_bid(ag[k]),ex_ask(ag[k])});
            }
        }
        if(!draining and !pending.empty() and get<0>(pending.top())<=t){
            drain(t);
        }
    };
    auto schedule_segment=[&](double now,int id,long long spread,long long d){
        const SegCell *c=seg_cell(p,spread,d);
        bool move=false;
        double life=0;
        if(c==nullptr){
            life=draw(p.cancel_life);
        }
        else{
            move=uniform01()<c->move_prob;
            life=draw(move?c->move_life:c->cancel_life);
        }
        if(now+life<end_time){
            segs.push({now+life,id,serial[id],move?1:0});
        }
    };
    auto do_move=[&](double t,int id,const Hist &h){
        bool buy=order_buy[id];
        long long old_price=order_price[id];
        Side side=buy?Side::Buy:Side::Sell;
        long long b0=ob.best_bid();
        long long a0=ob.best_ask();
        long long own=buy?b0:a0;
        if(own==old_price and ob.orders_at(side,own)==1){
            own=buy?ob.best_bid_below(own):ob.best_ask_above(own);
        }
        long long other=buy?a0:b0;
        long long d=llround(draw(h));
        long long ref=start_price;
        long long price=0;
        if(buy){
            if(own!=OrderBook::none){
                ref=own;
            }
            else if(other!=OrderBook::none){
                ref=other-1;
            }
            price=max(1LL,min(max_ticks,ref-d));
            if(other!=OrderBook::none and price>=other){
                price=ref;
                d=0;
                moves_to_best++;
            }
        }
        else{
            if(own!=OrderBook::none){
                ref=own;
            }
            else if(other!=OrderBook::none){
                ref=other+1;
            }
            price=max(1LL,min(max_ticks,ref+d));
            if(other!=OrderBook::none and price<=other){
                price=ref;
                d=0;
                moves_to_best++;
            }
        }
        long long spread=max_ticks;
        if(own!=OrderBook::none and other!=OrderBook::none){
            spread=max(1LL,buy?other-own:own-other);
        }
        int qty=remaining[id];
        size_t before=ob.trades().size();
        if(price==old_price){
            if(!dg.keep_priority){
                orders<<"MODIFY "<<id<<' '<<qty+1<<' '<<formatPrice(price)<<'\n';
                if(ob.modify(id,qty+1,price)!=ModifyResult::ok){
                    fail("move of order #"+to_string(id)+" was rejected or traded");
                }
            }
            same_price_moves++;
        }
        orders<<"MODIFY "<<id<<' '<<qty<<' '<<formatPrice(price)<<'\n';
        if(ob.modify(id,qty,price)!=ModifyResult::ok or ob.trades().size()!=before){
            fail("move of order #"+to_string(id)+" was rejected or traded");
        }
        bool record=t>=warmup;
        double stamp=stamp_of(t);
        if(record){
            message(stamp,3,id,qty,old_price,buy);
        }
        msg_id[id]=next_msg;
        next_msg++;
        if(record){
            message(stamp,1,id,qty,price,buy);
        }
        order_price[id]=price;
        serial[id]++;
        schedule_segment(t,id,spread,d);
        mm_trigger(t,all_mm);
        track(b0,a0);
        check_move(t);
        redraw(t);
    };
    while(true){
        double next_cancel=INFINITY;
        if(!cancels.empty()){
            next_cancel=cancels.top().first;
        }
        while(!extra.empty() and get<2>(extra.top())!=moves){
            extra.pop();
        }
        double next_extra=INFINITY;
        if(!extra.empty()){
            next_extra=get<0>(extra.top());
        }
        double next_piece=INFINITY;
        if(!pieces.empty()){
            next_piece=get<0>(pieces.top());
        }
        double next_replace=INFINITY;
        if(!replaces.empty()){
            next_replace=get<0>(replaces.top());
        }
        while(!segs.empty() and (remaining[get<1>(segs.top())]==0 or serial[get<1>(segs.top())]!=get<2>(segs.top()))){
            segs.pop();
        }
        double next_seg=INFINITY;
        if(!segs.empty()){
            next_seg=get<0>(segs.top());
        }
        double next_split=INFINITY;
        if(!splits.empty()){
            next_split=splits.top();
        }
        double t=min(min(min(next_new,next_aggressive),min(next_cancel,next_extra)),min(min(next_piece,next_replace),min(next_seg,next_split)));
        if(!pending.empty() and get<0>(pending.top())<=t and get<0>(pending.top())<end_time){
            double now=get<0>(pending.top());
            advance(now,false);
            drain(now);
            continue;
        }
        if(t>=end_time){
            break;
        }
        if(agents>0){
            advance(t,false);
        }
        bool record=t>=warmup;
        double stamp=open_time+(t-warmup);
        if(t==next_cancel or t==next_extra or t==next_seg){
            int id=0;
            if(t==next_cancel){
                id=cancels.top().second;
                cancels.pop();
            }
            else if(t==next_extra){
                id=get<1>(extra.top());
                int kind=get<3>(extra.top());
                long long ser=get<4>(extra.top());
                extra.pop();
                if(remaining[id]==0){
                    continue;
                }
                if(v8 and ser!=serial[id]){
                    continue;
                }
                if(kind>0){
                    react_moves++;
                    if(!dg.split){
                        do_move(t,id,p.react_place[kind==2?1:0]);
                        continue;
                    }
                    splits.push(t);
                    split_moves++;
                }
                else{
                    extra_cancels++;
                }
            }
            else{
                id=get<1>(segs.top());
                int kind=get<3>(segs.top());
                segs.pop();
                if(kind==1){
                    seg_moves++;
                    if(!dg.split){
                        bool buy=order_buy[id];
                        long long own=buy?ob.best_bid():ob.best_ask();
                        long long d=buy?own-order_price[id]:order_price[id]-own;
                        do_move(t,id,move_hist(p,current_spread(),d));
                        continue;
                    }
                    splits.push(t);
                    split_moves++;
                }
                else{
                    seg_cancels++;
                }
            }
            cancel_commands++;
            orders<<"CANCEL "<<id<<'\n';
            long long b0=ob.best_bid();
            long long a0=ob.best_ask();
            if(ob.cancel(id)){
                if(record){
                    message(stamp,3,id,remaining[id],order_price[id],order_buy[id]);
                }
                if(replacing){
                    schedule_replace(t,id,b0,a0);
                }
                remaining[id]=0;
                resting--;
                live_remove(id);
                mm_trigger(t,all_mm);
                track(b0,a0);
                check_move(t);
                redraw(t);
            }
            continue;
        }
        bool split_new=t==next_split;
        if(split_new){
            splits.pop();
        }
        bool replace=t!=next_new and !split_new and t!=next_aggressive and t!=next_piece;
        bool market=t!=next_new and !split_new and !replace;
        bool piece=market and t!=next_aggressive;
        int replace_size=0;
        if(next_id>capacity){
            fail("order #"+to_string(next_id)+" would exceed the order book capacity of "+to_string(capacity)+" orders (expected "+to_string((long long)expected)+"); raise the safety factor");
        }
        if(ob.trades().size()+resting+mm_resting()+1>max_trades){
            fail("the next order could exceed the trade capacity of "+to_string(max_trades)+" trades");
        }
        long long bid=ob.best_bid();
        long long ask=ob.best_ask();
        long long spread_now=current_spread();
        long long place_d=0;
        const Hist *place_hist=nullptr;
        bool buy=false;
        if(replace){
            buy=get<2>(replaces.top());
            replace_size=get<3>(replaces.top());
            place_hist=&p.replace_place[get<4>(replaces.top())];
            replaces.pop();
            replace_placed++;
        }
        else if(piece){
            buy=get<2>(pieces.top());
            int left=get<3>(pieces.top());
            pieces.pop();
            if(left>1){
                pieces.push({t+draw(p.burst_gap),piece_seq++,buy,left-1});
            }
        }
        else if(market){
            buy=uniform01()*(rate_buy+rate_sell)<rate_buy;
            if(informing){
                buy=informed_side(t,bid,ask,buy);
            }
            if(bursts){
                parents++;
                int n=(int)llround(draw(p.burst_length));
                if(n>1){
                    pieces.push({t+draw(p.burst_gap),piece_seq++,buy,n-1});
                }
            }
        }
        else if(wide_model and spread_now>=2 and emptied!=0){
            bool on_emptied=uniform01()<p.wide_emptied_share;
            buy=on_emptied?emptied==1:emptied==-1;
            place_hist=on_emptied?&p.placement_wide_emptied:&p.placement_wide_other;
        }
        else{
            buy=uniform01()<0.5;
        }
        if(bursts and market and (buy?ask:bid)==OrderBook::none){
            pieces_skipped++;
            redraw(t);
            continue;
        }
        Order o;
        o.id=next_id;
        o.side=buy?Side::Buy:Side::Sell;
        o.price=0;
        double life=0;
        if(market and bursts){
            pieces_sent++;
            const Hist *size_hist=&p.burst_size_later;
            if(!piece){
                const RateBucket *qb=lookup(p.burst_by_queue,opposite_queue(buy));
                size_hist=(qb!=nullptr and !qb->hist.value.empty() and !dg.first_v6)?&qb->hist:&p.burst_size_first;
            }
            o.quantity=(int)llround(draw(*size_hist));
        }
        else if(market){
            const RateBucket *qb=lookup(p.aggressive_by_queue,opposite_queue(buy));
            const Hist &size_hist=(qb!=nullptr and !qb->hist.value.empty())?qb->hist:p.aggressive_size;
            o.quantity=(int)llround(draw(size_hist));
        }
        else{
            if(place_hist==nullptr){
                const RateBucket *sb=spread_bucket();
                place_hist=(sb!=nullptr and !sb->hist.value.empty())?&sb->hist:&p.placement;
            }
            long long d=llround(draw(*place_hist));
            long long ref=start_price;
            if(buy){
                if(bid!=OrderBook::none){
                    ref=bid;
                }
                else if(ask!=OrderBook::none){
                    ref=ask-1;
                }
                o.price=max(1LL,min(max_ticks,ref-d));
                if(ask!=OrderBook::none and o.price>=ask){
                    o.price=ref;
                    d=0;
                    moved_to_best++;
                }
            }
            else{
                if(ask!=OrderBook::none){
                    ref=ask;
                }
                else if(bid!=OrderBook::none){
                    ref=bid+1;
                }
                o.price=max(1LL,min(max_ticks,ref+d));
                if(bid!=OrderBook::none and o.price<=bid){
                    o.price=ref;
                    d=0;
                    moved_to_best++;
                }
            }
            limit_orders++;
            o.quantity=replace?replace_size:(int)llround(draw(p.new_size));
            place_d=d;
            if(!v8){
                life=draw(life_hist(p,spread_now,d));
            }
        }
        next_id++;
        orders<<(buy?"BUY ":"SELL ")<<o.quantity<<' '<<(market?string("MKT"):formatPrice(o.price))<<'\n';
        long long event_mid2[2]={0,0};
        for(int k=0;k<agents;k++){
            event_mid2[k]=quotes_of(ag[k])>0?ref_mid2(ag[k]):0;
        }
        size_t before=ob.trades().size();
        if(ob.add(o,market,0)!=AddResult::ok){
            fail("the engine rejected order #"+to_string(o.id));
        }
        const vector<Trade>&tr=ob.trades();
        int filled=0;
        for(size_t i=before;i<tr.size();i++){
            const Trade &x=tr[i];
            int rid=buy?x.sellOrderId:x.buyOrderId;
            filled+=x.quantity;
            if(agents>0 and is_mm[rid]){
                mm_maker_fill(ag[is_mm[rid]-1],t,rid,x.price,x.quantity,event_mid2[is_mm[rid]-1]);
            }
            else{
                remaining[rid]-=x.quantity;
                if(remaining[rid]==0){
                    resting--;
                    live_remove(rid);
                }
            }
            trades<<"TRADE buy #"<<x.buyOrderId<<" sell #"<<x.sellOrderId<<" "<<x.quantity<<" @ "<<formatPrice(x.price)<<'\n';
            if(record){
                message(stamp,4,rid,x.quantity,x.price,!buy);
            }
        }
        if(!market){
            if(o.quantity>filled){
                remaining[o.id]=o.quantity-filled;
                order_price[o.id]=o.price;
                order_buy[o.id]=buy;
                resting++;
                live_add(o.id);
                if(record){
                    message(stamp,1,o.id,remaining[o.id],o.price,buy);
                }
                if(v8){
                    schedule_segment(t,o.id,spread_now,place_d);
                }
            }
            if(!v8 and t+life<end_time){
                cancels.push({t+life,o.id});
            }
        }
        mm_trigger(t,all_mm);
        track(bid,ask);
        check_move(t);
        redraw(t);
    }
    orders.close();
    trades.close();
    messages.close();
    if(!orders or !trades or !messages){
        fail("error writing output files with prefix "+prefix);
    }
    cerr<<"sim: "<<next_id-1<<" orders, "<<cancel_commands<<" cancels, "<<ob.trades().size()<<" trades, "<<resting<<" resting at end, capacity "<<capacity<<" orders\n";
    cerr<<"sim: "<<moved_to_best<<" of "<<limit_orders<<" limit orders would have crossed and were placed at their own best ("<<fixed<<setprecision(3)<<(limit_orders?100.0*moved_to_best/limit_orders:0.0)<<"%)\n";
    if(bursts){
        cerr<<"sim: "<<parents<<" parent orders, "<<pieces_sent<<" pieces sent, "<<pieces_skipped<<" skipped because the opposite side was empty, "<<pieces.size()<<" still due at the end\n";
    }
    if(replacing){
        cerr<<"sim: "<<replace_scheduled<<" re-placements scheduled after cancels near the best, "<<replace_placed<<" placed, "<<replaces.size()<<" still due at the end\n";
    }
    if(v8){
        cerr<<"sim: "<<seg_moves<<" scheduled moves, "<<seg_cancels<<" scheduled final cancels, "<<react_moves<<" extra moves after mid moves, "<<moves_to_best<<" moves would have crossed and went to their own best, "<<same_price_moves<<" moves kept their price and "<<(dg.keep_priority?"their place in the queue":"went to the back of the queue")<<"\n";
    }
    if(dg.split or dg.keep_priority or dg.first_v6 or dg.react_off){
        cerr<<"sim: DIAGNOSTIC SWITCHES, not a simulator version: move_mode "<<(dg.split?"split":"modify")<<", same_price "<<(dg.keep_priority?"keep":"lose")<<", first_piece "<<(dg.first_v6?"v6":"queue")<<", move_react "<<(dg.react_off?"off":"on")<<"; "<<split_moves<<" moves split into a final cancel and an independent new order\n";
    }
    cerr<<"sim: "<<moves<<" mid-price moves, "<<examined<<" resting orders examined ("<<setprecision(1)<<(moves?(double)examined/moves:0.0)<<" per move), "<<extra_scheduled<<" extra cancels scheduled, "<<extra_cancels<<" carried out\n";
    if(informing){
        cerr<<"sim: STRESS TEST, not part of the validated simulator: informed flow, fraction "<<defaultfloat<<setprecision(10)<<inf.fraction<<", sigma "<<inf.sigma<<" ticks per square root second; ";
        cerr<<informed_orders<<" of "<<informed_seen<<" aggressive parent orders with a two-sided book were informed ("<<informed_flipped<<" changed side, "<<informed_ties<<" kept it because the true price equalled the mid); ";
        cerr<<"mean |true price - mid| at their arrivals "<<fixed<<setprecision(3)<<(informed_seen?true_gap_sum/informed_seen:0.0)<<" ticks\n";
    }
    if(agents==0){
        return 0;
    }
    if(agents==2){
        cerr<<"sim: two market makers; "<<cross_trades<<" trades between them ("<<cross_qty<<" shares); "<<order_draws<<" events triggered both with the same latency, mm2 reacted first after "<<order_second_first<<" of them (order drawn at random)\n";
    }
    advance(end_time,true);
    if((double)whole_seconds<seconds){
        for(int k=0;k<agents;k++){
            pnl_row(ag[k],end_time);
        }
    }
    for(int k=0;k<agents;k++){
        Agent &m=ag[k];
        const MMConfig &mm=m.cfg;
        const string &tag=m.tag;
        ofstream mm_fills(prefix+"_"+tag+"_fills.csv",ios::binary);
        mm_fills<<fixed<<setprecision(9)<<"time,order_id,side,price,qty,mid,ahead,mid_1s,mid_10s,mid_60s,taker\n";
        long long adverse2[3]={0,0,0};
        long long known_qty[3]={0,0,0};
        long long known_fills[3]={0,0,0};
        for(auto &f:m.fills){
            mm_fills<<stamp_of(f.t)<<','<<f.id<<','<<(f.buy?"BUY":"SELL")<<','<<formatPrice(f.price)<<','<<f.qty<<','<<fmt_half(f.mid2)<<','<<f.ahead;
            for(int h=0;h<3;h++){
                mm_fills<<',';
                if(f.later[h]>=0){
                    mm_fills<<fmt_half(f.later[h]);
                    adverse2[h]+=(f.buy?f.mid2-f.later[h]:f.later[h]-f.mid2)*f.qty;
                    known_qty[h]+=f.qty;
                    known_fills[h]++;
                }
            }
            mm_fills<<','<<(f.taker?1:0)<<'\n';
        }
        m.orders.close();
        m.pnl.close();
        mm_fills.close();
        if(!m.orders or !m.pnl or !mm_fills){
            fail("error writing market maker output files with prefix "+prefix);
        }
        long long final_mid2=max(0LL,ref_mid2(m));
        long long total2=2*m.cash+m.inv*final_mid2;
        cerr<<tag<<": policy "<<(mm.patient?"patient":"eager")<<", offset "<<mm.offset<<", size "<<mm.size<<", skew "<<defaultfloat<<setprecision(10)<<mm.skew<<(mm.retreat?" (skew_mode retreat)":"")<<", limit "<<mm.limit<<", tol "<<mm.tol<<", latency "<<mm.latency<<" ms\n";
        cerr<<tag<<": "<<m.placed<<" orders placed, "<<m.cancels<<" cancels, "<<m.modifies<<" quantity reductions, "<<quotes_of(m)<<" resting at end\n";
        cerr<<tag<<": "<<m.fills.size()<<" fills ("<<fixed<<setprecision(1)<<m.fills.size()*3600.0/seconds<<" per hour, "<<m.taker_fills<<" as taker), buy volume "<<m.bought<<", sell volume "<<m.sold<<"\n";
        if(agents==2){
            cerr<<tag<<": "<<m.other_fills<<" fills with the other market maker ("<<m.other_qty<<" shares, "<<m.other_taker<<" as taker)\n";
        }
        cerr<<tag<<": final inventory "<<m.inv<<", max absolute inventory "<<m.max_inv<<"\n";
        if(!m.fees){
            cerr<<tag<<": cash "<<fmt_half(2*m.cash)<<", final mid "<<fmt_half(final_mid2)<<"\n";
            cerr<<tag<<": total profit "<<fmt_half(total2)<<" = spread earned "<<fmt_half(m.spread2)<<" + inventory profit "<<fmt_half(total2-m.spread2)<<"\n";
        }
        else{
            long long rebates=mm.rebate*m.passive_qty;
            long long paid=mm.take_fee*m.taker_qty;
            long long gross=total2*money_per_half;
            cerr<<tag<<": cash "<<fmt_money(m.cash*money_per_tick+rebates-paid)<<", final mid "<<fmt_half(final_mid2)<<" (cash includes rebates and fees)\n";
            cerr<<tag<<": gross trading profit "<<fmt_money(gross)<<" = spread earned "<<fmt_money(m.spread2*money_per_half)<<" + inventory profit "<<fmt_money(gross-m.spread2*money_per_half)<<"\n";
            cerr<<tag<<": rebates earned "<<fmt_money(rebates)<<" ("<<fmt_money(mm.rebate)<<" per share on "<<m.passive_qty<<" passive shares), fees paid "<<fmt_money(paid)<<" ("<<fmt_money(mm.take_fee)<<" per share on "<<m.taker_qty<<" shares taken)\n";
            cerr<<tag<<": net profit "<<fmt_money(gross+rebates-paid)<<" = gross trading profit "<<fmt_money(gross)<<" + rebates earned "<<fmt_money(rebates)<<" - fees paid "<<fmt_money(paid)<<"\n";
        }
        cerr<<tag<<": average markout in ticks (quantity-weighted, positive = price moved against the market maker):";
        const char *names[3]={"1s","10s","60s"};
        for(int h=0;h<3;h++){
            cerr<<' '<<names[h]<<' ';
            if(known_qty[h]>0){
                cerr<<setprecision(3)<<adverse2[h]/(2.0*known_qty[h]);
            }
            else{
                cerr<<"n/a";
            }
            cerr<<" ("<<known_fills[h]<<" fills)";
        }
        cerr<<"\n";
        if(!m.fees){
            cerr<<tag<<": max drawdown "<<fmt_half(m.drawdown2)<<" (per-second profit series)\n";
        }
        else{
            cerr<<tag<<": max drawdown "<<fmt_money(m.drawdown_net)<<" (per-second net profit series)\n";
        }
    }
    return 0;
}