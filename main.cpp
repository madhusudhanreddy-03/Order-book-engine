#include <bits/stdc++.h>
#include <cassert>
using namespace std;

// we are using integer ticks because if 0.1 and 0.2 are added then it will be 0.30000000000000004 in floating point representation but in integer ticks it will be 30 which is correct.
// So even if buyer and seller prices are same the trade will not happen because of floating point precision issues.
// So to avoid such floating point precision issues we are using integer ticks.

// An order simply tells how many stocks a person wants to buy or sell and the price they are willing to pay or accept. A buyer specifies the maximum price they can pay per stock, while a seller specifies the minimum price they are willing to accept.
// A market order is used when someone wants to buy or sell stocks immediately at the best price currently available in the market, without setting any specific price limit. The buyer is ready to pay the available price, while the seller is ready to accept the best available buying price. 

/*
Input:
    BUY|SELL quantity price
    BUY|SELL quantity MKT
    CANCEL id

Output:
    Invalid order/price and failed cancel messages are printed in input order, before the trades
    After processing all commands, all trades are printed first,
    followed by the remaining order book.
*/

const long long ticks_per_rupee=100;
const long long max_ticks=1000000;
long long cancel_ok=0;
long long modify_ok=0;

enum class Side{ 
    Buy,
    Sell
};
struct Order{
    int id;
    Side side;
    long long price;
    int quantity;
};

// Each side is an array indexed by price in ticks. best_bid/best_ask track the best non-empty level; count_bid/count_ask count resting orders, so an empty side is detected without scanning

struct Node{
    Order o;
    int prev,next;
};
vector<Node>pool;
int pool_used=0;
int free_head=-1;
struct Level{
    int head=-1,tail=-1;
};
vector<Level>bids(max_ticks+1);
vector<Level>asks(max_ticks+1);
long long best_bid=0;
long long best_ask=max_ticks+1;
int count_bid=0;
int count_ask=0;
int alloc_node(const Order& o){
    int i;
    if(free_head!=-1){
        i=free_head;
        free_head=pool[i].next;
    }
    else{
        assert(pool_used<(int)pool.size());
        i=pool_used++;
    }
    pool[i].o=o;
    pool[i].prev=-1;
    pool[i].next=-1;
    return i;
}
void free_node(int i){
    pool[i].next=free_head;
    free_head=i;
}
void push_back(Level& L,int i){
    pool[i].prev=L.tail;
    pool[i].next=-1;
    if(L.tail!=-1)
    pool[L.tail].next=i;
    else
    L.head=i;
    L.tail=i;
}
void unlink(Level& L,int i){
    int p=pool[i].prev;
    int n=pool[i].next;
    if(p!=-1)
    pool[p].next=n;
    else
    L.head=n;
    if(n!=-1)
    pool[n].prev=p;
    else
    L.tail=p;
}

vector<int>loc;
struct Trade{
    int buyOrderId;
    int sellOrderId;
    long long price;
    int quantity;
};
vector<Trade>Trades;
struct Command{
    int type;        // 0 = order, 1 = cancel, 2 = invalid order, 3 = invalid price, 4 = modify
    Order o;         // used when type is 0
    bool is_market;  // used when type is 0
    char tif;
    int cancel_id;   // used when type is 1
};
vector<Command>commands;
struct Msg{
    int type;   // 1 = cancel failed, 2 = invalid order, 3 = invalid price, 4 = FOK killed, 5 = modify failed
    int id;     // used when type is 1, 4 or 5
};
vector<Msg>msgs;
string formatPrice(long long price){
    string value;
    long long whole=price/ticks_per_rupee;
    long long paise=price%ticks_per_rupee;
    string paise_str=to_string(paise);
    if(paise<10){
        paise_str='0'+paise_str;
    }
    value=to_string(whole)+'.'+paise_str;
    return value;
}
void printOrder(const Order&o){
    string value=formatPrice(o.price);
    cout<<"#"<<o.id<<' '<<(o.side==Side::Buy?"BUY":"SELL")<<' '<<o.quantity<<' '<<'@'<<' '<<value<<'\n';
}
bool parse_price(const string &price_str,long long &price){
    price=0;
    if(price_str=="MKT"){
        return true;
    }
    for(auto c:price_str){
        if(!isdigit((unsigned char)c) and c!='.'){  // If price is negative or not a number then reject the order
            return false;
        }
    }
    int idx=-1;
    int cnt_dots=0;
    for(int i=0;i<(int)price_str.size();i++){
        if(price_str[i]=='.'){
            idx=i;
            cnt_dots++;
        }
    }
    int n=price_str.size(); 
    if((n-1-idx>2 or cnt_dots>1) and idx!=-1){
        return false; // If price has more than 2 decimal places then reject the order i.e. if price is not a multiple of tick size then reject the order
    }
    bool found=false;
    for(auto c:price_str){
        if(c=='.'){
            continue;
        }
        if(c!='0'){
            found=true;
        }
    }
    if(!found){
        return false; // If price is zero then reject the order
    }
    found=false;
    int cnt=0;
    for(auto c:price_str){
        if(c=='.'){
            found=true;
            continue;
        }
        if(found){
            cnt++;
        }
        if(price>((LLONG_MAX-(c-'0'))/10)){
            return false; // If price is greater than LLONG_MAX then reject the order
        }
        price=price*10+(c-'0');
    }
    if(cnt==1){
        if(price>LLONG_MAX/10){
            return false; // If price is greater than LLONG_MAX then reject the order
        }
        price*=10;
    }
    else if(cnt==0){
        if(price>LLONG_MAX/100){
            return false; // If price is greater than LLONG_MAX then reject the order
        }
        price*=100;
    }
    if(price>max_ticks)
    return false;
    return true;
}
bool validate_order(const string &side_str,int quantity){
    if(quantity<=0){
        return false; // If quantity is negative or zero then reject the order
    }
    if(side_str!="BUY" and side_str!="SELL"){
        return false; // If side is not Buy or Sell then reject the order
    }
    return true;
}
bool parse_int(const string &s,int &value){
    value=0;
    int n=s.size();
    int i=0;
    bool neg=false;
    if(i<n and (s[i]=='+' or s[i]=='-')){
        neg=(s[i]=='-');
        i++;
    }
    if(i==n){
        return false;
    }
    long long v=0;
    for(;i<n;i++){
        if(!isdigit((unsigned char)s[i])){
            return false;
        }
        v=v*10+(s[i]-'0');
        if(v>(long long)INT_MAX+1){
            return false;
        }
    }
    if(neg){
        v=-v;
    }
    if(v>INT_MAX){
        return false;
    }
    value=(int)v;
    return true;
}
void split_words(const string &line,vector<string> &words){
    words.clear();
    int n=line.size();
    int i=0;
    while(i<n){
        while(i<n and (line[i]==' ' or line[i]=='\t')){
            i++;
        }
        int j=i;
        while(j<n and line[j]!=' ' and line[j]!='\t'){
            j++;
        }
        if(j>i){
            words.emplace_back(line,i,j-i);
        }
        i=j;
    }
}
int parse_line(string &line,vector<string> &words,Order &o,bool &is_market,int &tif,int &cancel_id){
    if(!line.empty() and line.back()=='\r'){
        line.pop_back();
    }
    split_words(line,words);
    if(words.empty()){
        return -1;
    }
    if(words[0]=="CANCEL"){
        if(words.size()!=2 or !parse_int(words[1],cancel_id)){
            return 4;
        }
        return 1;
    }
    if(words[0]=="MODIFY"){
        int new_quantity=0;
        if(words.size()!=4 or !parse_int(words[1],cancel_id) or !parse_int(words[2],new_quantity) or new_quantity<=0){
            return 4;
        }
        if(words[3]=="MKT"){
            return 4;
        }
        if(!parse_price(words[3],o.price)){
            return 6;
        }
        o.quantity=new_quantity;
        return 5;
    }
    int quantity=0;
    if((words.size()!=3 and words.size()!=4) or !parse_int(words[1],quantity)){
        return 2;
    }
    tif=0;
    if(words.size()==4){
        if(words[3]=="IOC"){
            tif=1;
        }
        else if(words[3]=="FOK"){
            tif=2;
        }
        else{
            return 2;
        }
    }
    if(!validate_order(words[0],quantity)){
        return 2;
    }
    if(!parse_price(words[2],o.price)){
        return 3;
    }
    is_market=false;
    if(words[2]=="MKT"){
        if(words[0]=="SELL"){
            o.price=0;
        }
        else{
            o.price=LLONG_MAX;
        }
        is_market=true;
    }
    o.quantity=quantity;
    if(words[0]=="BUY"){
        o.side=Side::Buy;
    }
    else{
        o.side=Side::Sell;
    }
    return 0;
}
void addOrder(const Order &o){
    int i=alloc_node(o);
    if(o.side==Side::Buy){
        push_back(bids[o.price],i);
        count_bid++;
        if(o.price>best_bid){
            best_bid=o.price;
        }
    }
    else{
        count_ask++;
        push_back(asks[o.price],i);
        if(o.price<best_ask){
            best_ask=o.price;
        }
    }
    loc[o.id]=i;
}
// Every trade happens at the price of the order already present in the book. For market orders, we use LLONG_MAX (BUY) or 0 (SELL) so they can match at any available price. If some quantity is still left, we add it to the book only for limit orders.
bool fok_fillable(const Order &o){
    long long need=o.quantity;
    long long got=0;
    int seen=0;
    if(o.side==Side::Buy){
        for(long long p=best_ask;p<=max_ticks and p<=o.price and seen<count_ask;p++){
            for(int j=asks[p].head;j!=-1;j=pool[j].next){
                got+=pool[j].o.quantity;
                seen++;
                if(got>=need){
                    return true;
                }
            }
        }
    }
    else{
        for(long long p=best_bid;p>=1 and p>=o.price and seen<count_bid;p--){
            for(int j=bids[p].head;j!=-1;j=pool[j].next){
                got+=pool[j].o.quantity;
                seen++;
                if(got>=need){
                    return true;
                }
            }
        }
    }
    return false;
}
bool processOrder(Order o,bool is_market,int tif){
    if(tif==2 and !fok_fillable(o)){
        return false;
    }
    if(o.side==Side::Buy){
        while(count_ask>0){
            auto price=best_ask;
            auto &orders=asks[best_ask];
            if(o.price<price){
                break;
            }
            while(o.quantity>0 and orders.head!=-1){
                int h=orders.head;
                Order &ord=pool[h].o;
                if(o.quantity<=ord.quantity){
                    Trades.push_back({o.id,ord.id,ord.price,o.quantity});
                    ord.quantity-=o.quantity;
                    o.quantity=0;
                    if(!ord.quantity){
                        loc[ord.id]=-1;
                        unlink(orders,h);
                        free_node(h);
                        count_ask--;
                    }
                    break;
                }
                else{
                    Trades.push_back({o.id,ord.id,ord.price,ord.quantity});
                    o.quantity-=ord.quantity;
                    loc[ord.id]=-1;
                    unlink(orders,h);
                    free_node(h);
                    count_ask--;
                }
            }
            if(orders.head==-1){
                while(asks[best_ask].head==-1 and count_ask>0)
                best_ask++;
                if(!count_ask)   
                best_ask=max_ticks+1;
            }
            if(o.quantity<=0){
                break;
            }
        }
    }
    else{
        while(count_bid>0){
            auto price=best_bid;
            auto &orders=bids[best_bid];
            if(o.price>price){
                break;
            }
            while(o.quantity>0 and orders.head!=-1){
                int h=orders.head;
                Order &ord=pool[h].o;
                if(o.quantity<=ord.quantity){
                    Trades.push_back({ord.id,o.id,ord.price,o.quantity});
                    ord.quantity-=o.quantity;
                    o.quantity=0;
                    if(!ord.quantity){
                        loc[ord.id]=-1;
                        unlink(orders,h);
                        free_node(h);
                        count_bid--;
                    }
                    break;
                }
                else{
                    Trades.push_back({ord.id,o.id,ord.price,ord.quantity});
                    o.quantity-=ord.quantity;
                    loc[ord.id]=-1;
                    unlink(orders,h);
                    free_node(h);
                    count_bid--;
                }
            }
            if(orders.head==-1){
                while(bids[best_bid].head==-1 and count_bid>0){
                    best_bid--;
                }
                if(count_bid==0)
                best_bid=0;
            }
            if(o.quantity<=0){
                break;
            }
        }
    }
    if(o.quantity>0 and !is_market and tif==0){
        addOrder(o);
    }
    return true;
}
bool cancelOrder(int id){
    if(id<=0 or id>=(int)loc.size() or loc[id]==-1)
    return false;
    int i=loc[id];
    Side side=pool[i].o.side;
    long long price=pool[i].o.price;
    if(side==Side::Buy){
        auto &orders=bids[price];
        if(orders.head==-1){
            return false;
        }
        unlink(orders,i);
        count_bid--;
        if(orders.head==-1){
            if(best_bid==price){
                if(count_bid==0){
                    best_bid=0;
                }
                else{
                    while(count_bid>0 and bids[best_bid].head==-1){
                        best_bid--;
                    }
                }
            }
        }
    }
    else{
        auto &orders=asks[price];
        if(orders.head==-1){
            return false;
        }
        unlink(orders,i);
        count_ask--;
        if(orders.head==-1){
            if(best_ask==price){
                if(count_ask==0){
                    best_ask=max_ticks+1;
                }
                else{
                    while(count_ask>0 and asks[best_ask].head==-1){
                        best_ask++;
                    }
                }
            }
        }
    }
    cancel_ok++;
    loc[id]=-1;
    free_node(i);
    return true;
}
bool modifyOrder(int id,int quantity,long long price){
    if(id<=0 or id>=(int)loc.size() or loc[id]==-1){
        return false;
    }
    int i=loc[id];
    Order o=pool[i].o;
    modify_ok++;
    if(o.price==price and quantity<=o.quantity){
        pool[i].o.quantity=quantity;
        return true;
    }
    if(o.side==Side::Buy){
        auto &orders=bids[o.price];
        unlink(orders,i);
        count_bid--;
        if(orders.head==-1 and best_bid==o.price){
            if(count_bid==0){
                best_bid=0;
            }
            else{
                while(count_bid>0 and bids[best_bid].head==-1){
                    best_bid--;
                }
            }
        }
    }
    else{
        auto &orders=asks[o.price];
        unlink(orders,i);
        count_ask--;
        if(orders.head==-1 and best_ask==o.price){
            if(count_ask==0){
                best_ask=max_ticks+1;
            }
            else{
                while(count_ask>0 and asks[best_ask].head==-1){
                    best_ask++;
                }
            }
        }
    }
    loc[id]=-1;
    free_node(i);
    o.quantity=quantity;
    o.price=price;
    processOrder(o,false,0);
    return true;
}
void print_book(){
    cout<<"BIDS:\n";
    for(int i=best_bid;i>=1;i--){
        for(int j=bids[i].head;j!=-1;j=pool[j].next){
            printOrder(pool[j].o);
        }
    }
    cout<<"ASKS:\n";
    for(int i=best_ask;i<=max_ticks;++i){
        for(int j=asks[i].head;j!=-1;j=pool[j].next){
            printOrder(pool[j].o);
        }
    }
}
void printTrades(){
    for(auto &t:Trades){
        string price=formatPrice(t.price);
        cout<<"TRADE buy #"<<t.buyOrderId<<" sell #"<<t.sellOrderId<<" "<<t.quantity<<" @ "<<price<<'\n';
    }
}

// If the prices are negative or zero the order will be rejected
// Prices that are not multiples of one tick (0.01) will be rejected.
// Prices which are greater than LLONG_MAX will be rejected
// Prices which are not having decimal places or whole number places are considered as valid prices
// A cancel command is not an order, so it does not get a new order ID.

int main(){
    ios::sync_with_stdio(false);
    cin.tie(nullptr);

    long long p;
    assert(parse_price("101.05",p) && p == 10105);
    assert(parse_price("101.5",p)  && p == 10150);
    assert(parse_price("101",p)    && p == 10100);
    assert(parse_price("0.05",p)   && p == 5);
    assert(parse_price(".5",p)     && p == 50);
    assert(parse_price("5.",p)     && p == 500);
    assert(!parse_price("0.00",p));
    assert(!parse_price("1..5",p));
    assert(!parse_price(".",p));
    assert(!parse_price("101.055",p));
    assert(!parse_price("-5.00",p));
    assert(!parse_price("99999999999999999999",p));

    string line;
    vector<string>words;
    int id_assign=1;
    commands.reserve(1000000);
    auto start1=chrono::steady_clock::now();
    while(getline(cin,line)){
        Order o{};
        bool is_market=false;
        int tif=0;
        int cancel_id=0;
        int r=parse_line(line,words,o,is_market,tif,cancel_id);
        if(r==-1){
            continue;
        }
        if(r==1){
            commands.push_back({1,Order{},false,0,cancel_id});
            continue;
        }
        if(r>=4){
            if(r==4){
                commands.push_back({2,Order{},false,0,0});
            }
            else if(r==5){
                commands.push_back({4,o,false,0,cancel_id});
            }
            else{
                commands.push_back({3,Order{},false,0,0});
            }
            continue;
        }
        o.id=id_assign;
        id_assign++;
        if(r==0){
            commands.push_back({0,o,is_market,(char)tif,0});
        }
        else{
            commands.push_back({r,Order{},false,0,0});
        }
    }
    auto end1=chrono::steady_clock::now();
    vector<long long>lat,lat_cancel;
    vector<long long>lat_modify;
    lat.reserve(commands.size());
    lat_cancel.reserve(commands.size());
    loc.assign(id_assign,-1);
    msgs.reserve(commands.size());
    int order_cnt=0;
    int modify_cnt=0;
    for(auto &c:commands){
        if(c.type==0)
        order_cnt++;
        if(c.type==4){
            modify_cnt++;
        }
    }
    lat_modify.reserve(modify_cnt);
    Trades.reserve(2*((size_t)order_cnt+(size_t)modify_cnt));
    pool.resize(order_cnt);
    auto start2=chrono::steady_clock::now();
    for(auto &c:commands){
        if(c.type==0){
            auto t1=chrono::steady_clock::now();
            if(!processOrder(c.o,c.is_market,c.tif)){
                msgs.push_back({4,c.o.id});
            }
            auto t2=chrono::steady_clock::now();
            lat.push_back(chrono::duration_cast<chrono::nanoseconds>(t2-t1).count());
        }
        else if(c.type==1){
            auto t1=chrono::steady_clock::now();
            if(!cancelOrder(c.cancel_id)){
                msgs.push_back({1,c.cancel_id});
            }
            auto t2=chrono::steady_clock::now();
            lat_cancel.push_back(chrono::duration_cast<chrono::nanoseconds>(t2-t1).count());
        }
        else if(c.type==2){
            msgs.push_back({2,0});
        }
        else if(c.type==3){
            msgs.push_back({3,0});
        }
        else if(c.type==4){
            auto t1=chrono::steady_clock::now();
            if(!modifyOrder(c.cancel_id,c.o.quantity,c.o.price)){
                msgs.push_back({5,c.cancel_id});
            }
            auto t2=chrono::steady_clock::now();
            lat_modify.push_back(chrono::duration_cast<chrono::nanoseconds>(t2-t1).count());
        }
    }
    auto end2=chrono::steady_clock::now();
    // messages are printed in input order, after timing and before the trades
    for(auto &m:msgs){
        if(m.type==1){
            cout<<"Cancel failed: #"<<m.id<<" not found\n";
        }
        else if(m.type==2){
            cout<<"Invalid order\n";
        }
        else if(m.type==3){
            cout<<"Invalid price\n";
        }
        else if(m.type==4){
            cout<<"FOK killed: #"<<m.id<<'\n';
        }
        else{
            cout<<"Modify failed: #"<<m.id<<" not found\n";
        }
    }
    sort(lat.begin(),lat.end());
    sort(lat_cancel.begin(),lat_cancel.end());
    sort(lat_modify.begin(),lat_modify.end());
    int sz=lat.size();
    if(sz){
        double p50=lat[(int)(0.50*sz)]/1000.0;
        double p99=lat[(int)(0.99*sz)]/1000.0;
        double p999=lat[(int)(0.999*sz)]/1000.0;
        double mx=lat.back()/1000.0;
        cerr<<"P50 latency: "<<p50<<" us\n";
        cerr<<"P99 latency: "<<p99<<" us\n";
        cerr<<"P99.9 latency: "<<p999<<" us\n";
        cerr<<"Maximum latency: "<<mx<<" us\n";
    }
    int sz1=lat_cancel.size();
    if(sz1){
        double P50=lat_cancel[(int)(0.50*sz1)]/1000.0;
        double P99=lat_cancel[(int)(0.99*sz1)]/1000.0;
        double P999=lat_cancel[(int)(0.999*sz1)]/1000.0;
        double mx1=lat_cancel.back()/1000.0;
        cerr<<"Cancels: "<<lat_cancel.size()<<'\n';
        cerr<<"Cancel_ok: "<<cancel_ok<<'\n';
        cerr<<"P50 latency: "<<P50<<" us\n";
        cerr<<"P99 latency: "<<P99<<" us\n";
        cerr<<"P99.9 latency: "<<P999<<" us\n";
        cerr<<"Maximum latency: "<<mx1<<" us\n";
    }
    int sz2=lat_modify.size();
    if(sz2){
        double M50=lat_modify[(int)(0.50*sz2)]/1000.0;
        double M99=lat_modify[(int)(0.99*sz2)]/1000.0;
        double M999=lat_modify[(int)(0.999*sz2)]/1000.0;
        double mx2=lat_modify.back()/1000.0;
        cerr<<"Modifies: "<<lat_modify.size()<<'\n';
        cerr<<"Modify_ok: "<<modify_ok<<'\n';
        cerr<<"P50 latency: "<<M50<<" us\n";
        cerr<<"P99 latency: "<<M99<<" us\n";
        cerr<<"P99.9 latency: "<<M999<<" us\n";
        cerr<<"Maximum latency: "<<mx2<<" us\n";
    }
    printTrades();
    print_book();
    double secs1=chrono::duration<double>(end1-start1).count();
    double secs2=chrono::duration<double>(end2-start2).count();
    long long total_orders=id_assign-1;
    cerr<<"Load time: "<<secs1<<" seconds\n";
    cerr<<"Matching time: "<<secs2<<" seconds\n";
    if(secs2>0){
        cerr<<"Orders per second: "<<(long long)total_orders/secs2<<'\n';
    }
}