#include <bits/stdc++.h>
#include "orderbook.h"
using namespace std;

const double warmup=300.0;
const double open_time=34200.0;
const long long start_price=3100;
const double safety=2.5;
const int capacity_margin=1000;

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
};
mt19937_64 rng;
[[noreturn]] void fail(const string &msg){
    cerr<<"sim: "<<msg<<'\n';
    exit(1);
}
double uniform01(){
    return (rng()>>11)*(1.0/9007199254740992.0);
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
bool read_life_cell(istream &in,Params &p){
    LifeCell c;
    if(!(in>>c.spread_lo>>c.spread_hi>>c.lo>>c.hi) or c.spread_lo>c.spread_hi or c.lo>c.hi or !read_hist(in,c.life,0)){
        return false;
    }
    for(auto &x:p.life_cells){
        if(c.spread_lo<=x.spread_hi and x.spread_lo<=c.spread_hi and c.lo<=x.hi and x.lo<=c.hi){
            return false;
        }
    }
    p.life_cells.push_back(c);
    return true;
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
            ok=read_life_cell(in,p);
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
    if(argc!=5){
        cerr<<"usage: sim <params file> <seed> <seconds> <out prefix>\n";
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
    rng.seed(seed);
    double end_time=warmup+seconds;
    double expected=(p.new_rate+p.aggressive_rate)*end_time;
    if(expected*safety+capacity_margin>INT_MAX/4){
        fail("expected number of orders is too large for the order book");
    }
    int capacity=(int)ceil(expected*safety)+capacity_margin;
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
    auto message=[&](double stamp,int type,int id,int size,long long price,bool buy){
        messages<<stamp<<','<<type<<','<<id<<','<<size<<','<<price*100<<','<<(buy?1:-1)<<'\n';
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
    auto queue_rate=[&](long long q){
        const RateBucket *b=lookup(p.aggressive_by_queue,q);
        if(b==nullptr){
            return p.aggressive_rate/2;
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
    priority_queue<tuple<double,int,long long>,vector<tuple<double,int,long long>>,greater<tuple<double,int,long long>>>extra;
    long long last_mid=-1;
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
            bool up=m>last_mid;
            for(int i=0;i<(int)live.size() and !p.move_cancel.empty();i++){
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
                        extra.push({now+c.wlo-log(1-uniform01()*prob)/c.rate,id,moves});
                        extra_scheduled++;
                        break;
                    }
                }
            }
        }
        last_mid=m;
    };
    int next_id=1;
    long long cancel_commands=0;
    long long limit_orders=0;
    long long moved_to_best=0;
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
        double t=min(min(next_new,next_aggressive),min(next_cancel,next_extra));
        if(t>=end_time){
            break;
        }
        bool record=t>=warmup;
        double stamp=open_time+(t-warmup);
        if(t==next_cancel or t==next_extra){
            int id=0;
            if(t==next_cancel){
                id=cancels.top().second;
                cancels.pop();
            }
            else{
                id=get<1>(extra.top());
                extra.pop();
                if(remaining[id]==0){
                    continue;
                }
                extra_cancels++;
            }
            cancel_commands++;
            orders<<"CANCEL "<<id<<'\n';
            long long b0=ob.best_bid();
            long long a0=ob.best_ask();
            if(ob.cancel(id)){
                if(record){
                    message(stamp,3,id,remaining[id],order_price[id],order_buy[id]);
                }
                remaining[id]=0;
                resting--;
                live_remove(id);
                track(b0,a0);
                check_move(t);
                redraw(t);
            }
            continue;
        }
        bool market=t!=next_new;
        if(next_id>capacity){
            fail("order #"+to_string(next_id)+" would exceed the order book capacity of "+to_string(capacity)+" orders (expected "+to_string((long long)expected)+"); raise the safety factor");
        }
        if(ob.trades().size()+resting+1>max_trades){
            fail("the next order could exceed the trade capacity of "+to_string(max_trades)+" trades");
        }
        long long bid=ob.best_bid();
        long long ask=ob.best_ask();
        long long spread_now=current_spread();
        const Hist *place_hist=nullptr;
        bool buy=false;
        if(market){
            buy=uniform01()*(rate_buy+rate_sell)<rate_buy;
        }
        else if(wide_model and spread_now>=2 and emptied!=0){
            bool on_emptied=uniform01()<p.wide_emptied_share;
            buy=on_emptied?emptied==1:emptied==-1;
            place_hist=on_emptied?&p.placement_wide_emptied:&p.placement_wide_other;
        }
        else{
            buy=uniform01()<0.5;
        }
        Order o;
        o.id=next_id;
        o.side=buy?Side::Buy:Side::Sell;
        o.price=0;
        double life=0;
        if(market){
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
            o.quantity=(int)llround(draw(p.new_size));
            life=draw(life_hist(p,spread_now,d));
        }
        next_id++;
        orders<<(buy?"BUY ":"SELL ")<<o.quantity<<' '<<(market?string("MKT"):formatPrice(o.price))<<'\n';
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
            remaining[rid]-=x.quantity;
            if(remaining[rid]==0){
                resting--;
                live_remove(rid);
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
            }
            if(t+life<end_time){
                cancels.push({t+life,o.id});
            }
        }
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
    cerr<<"sim: "<<moves<<" mid-price moves, "<<examined<<" resting orders examined ("<<setprecision(1)<<(moves?(double)examined/moves:0.0)<<" per move), "<<extra_scheduled<<" extra cancels scheduled, "<<extra_cancels<<" carried out\n";
    return 0;
}