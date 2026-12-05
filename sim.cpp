#include <bits/stdc++.h>
#include "orderbook.h"
using namespace std;

const double warmup=300.0;
const double open_time=34200.0;
const long long start_price=3100;
const double safety=1.5;
const int capacity_margin=1000;

struct Hist{
    vector<double>value;
    vector<double>cum;
};
struct Params{
    double new_rate=-1;
    double aggressive_rate=-1;
    Hist placement;
    Hist new_size;
    Hist aggressive_size;
    Hist cancel_life;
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
    double next_new=exponential(p.new_rate);
    double next_aggressive=exponential(p.aggressive_rate);
    int next_id=1;
    long long cancel_commands=0;
    while(true){
        double next_cancel=INFINITY;
        if(!cancels.empty()){
            next_cancel=cancels.top().first;
        }
        double t=min(next_new,min(next_aggressive,next_cancel));
        if(t>=end_time){
            break;
        }
        bool record=t>=warmup;
        double stamp=open_time+(t-warmup);
        if(t==next_cancel){
            int id=cancels.top().second;
            cancels.pop();
            cancel_commands++;
            orders<<"CANCEL "<<id<<'\n';
            if(ob.cancel(id)){
                if(record){
                    message(stamp,3,id,remaining[id],order_price[id],order_buy[id]);
                }
                remaining[id]=0;
                resting--;
            }
            continue;
        }
        bool market=t!=next_new;
        if(market){
            next_aggressive+=exponential(p.aggressive_rate);
        }
        else{
            next_new+=exponential(p.new_rate);
        }
        if(next_id>capacity){
            fail("order #"+to_string(next_id)+" would exceed the order book capacity of "+to_string(capacity)+" orders (expected "+to_string((long long)expected)+"); raise the safety factor");
        }
        if(ob.trades().size()+resting+1>max_trades){
            fail("the next order could exceed the trade capacity of "+to_string(max_trades)+" trades");
        }
        bool buy=uniform01()<0.5;
        Order o;
        o.id=next_id;
        o.side=buy?Side::Buy:Side::Sell;
        o.price=0;
        double life=0;
        if(market){
            o.quantity=(int)llround(draw(p.aggressive_size));
        }
        else{
            long long d=llround(draw(p.placement));
            long long bid=ob.best_bid();
            long long ask=ob.best_ask();
            long long ref=start_price;
            if(buy){
                if(bid!=OrderBook::none){
                    ref=bid;
                }
                else if(ask!=OrderBook::none){
                    ref=ask-1;
                }
                o.price=ref-d;
            }
            else{
                if(ask!=OrderBook::none){
                    ref=ask;
                }
                else if(bid!=OrderBook::none){
                    ref=bid+1;
                }
                o.price=ref+d;
            }
            o.price=max(1LL,min(max_ticks,o.price));
            o.quantity=(int)llround(draw(p.new_size));
            life=draw(p.cancel_life);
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
                if(record){
                    message(stamp,1,o.id,remaining[o.id],o.price,buy);
                }
            }
            if(t+life<end_time){
                cancels.push({t+life,o.id});
            }
        }
    }
    orders.close();
    trades.close();
    messages.close();
    if(!orders or !trades or !messages){
        fail("error writing output files with prefix "+prefix);
    }
    cerr<<"sim: "<<next_id-1<<" orders, "<<cancel_commands<<" cancels, "<<ob.trades().size()<<" trades, "<<resting<<" resting at end, capacity "<<capacity<<" orders\n";
    return 0;
}