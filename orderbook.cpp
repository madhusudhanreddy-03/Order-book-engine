#include "orderbook.h"
#include <bits/stdc++.h>
#include <cassert>
using namespace std;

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
static void printOrder(const Order&o){
    string value=formatPrice(o.price);
    cout<<"#"<<o.id<<' '<<(o.side==Side::Buy?"BUY":"SELL")<<' '<<o.quantity<<' '<<'@'<<' '<<value<<'\n';
}
OrderBook::OrderBook(int max_id,int max_orders,size_t max_trades):pool(max_orders),bids(max_ticks+1),asks(max_ticks+1),loc(max_id+1,-1){
    Trades.reserve(max_trades);
}
int OrderBook::alloc_node(const Order& o){
    int i;
    if(free_head!=-1){
        i=free_head;
        free_head=pool[i].next;
    }
    else{
        assert(pool_used<(int)pool.size() and "more resting orders than max_orders");
        i=pool_used++;
    }
    pool[i].o=o;
    pool[i].prev=-1;
    pool[i].next=-1;
    return i;
}
void OrderBook::free_node(int i){
    pool[i].next=free_head;
    free_head=i;
}
void OrderBook::push_back(Level& L,int i){
    pool[i].prev=L.tail;
    pool[i].next=-1;
    if(L.tail!=-1){
        pool[L.tail].next=i;
    }
    else{
        L.head=i;
    }
    L.tail=i;
}
void OrderBook::unlink(Level& L,int i){
    int p=pool[i].prev;
    int n=pool[i].next;
    if(p!=-1){
        pool[p].next=n;
    }
    else{
        L.head=n;
    }
    if(n!=-1){
        pool[n].prev=p;
    }
    else{
        L.tail=p;
    }
}
void OrderBook::addOrder(const Order &o){
    assert(o.id>=1 and o.id<(int)loc.size() and "order id above max_id");
    int i=alloc_node(o);
    if(o.side==Side::Buy){
        push_back(bids[o.price],i);
        count_bid++;
        if(o.price>top_bid){
            top_bid=o.price;
        }
    }
    else{
        count_ask++;
        push_back(asks[o.price],i);
        if(o.price<top_ask){
            top_ask=o.price;
        }
    }
    loc[o.id]=i;
}
bool OrderBook::fok_fillable(const Order &o)const{
    long long need=o.quantity;
    long long got=0;
    int seen=0;
    if(o.side==Side::Buy){
        for(long long p=top_ask;p<=max_ticks and p<=o.price and seen<count_ask;p++){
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
        for(long long p=top_bid;p>=1 and p>=o.price and seen<count_bid;p--){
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
AddResult OrderBook::add(Order o,bool is_market,int tif){
    if(o.quantity<=0){
        return AddResult::invalid_quantity;
    }
    if(is_market){
        if(o.side==Side::Buy){
            o.price=LLONG_MAX;
        }
        else{
            o.price=0;
        }
    }
    else if(o.price<1 or o.price>max_ticks){
        return AddResult::invalid_price;
    }
    if(tif==2 and !fok_fillable(o)){
        return AddResult::fok_killed;
    }
    if(o.side==Side::Buy){
        while(count_ask>0){
            auto price=top_ask;
            auto &orders=asks[top_ask];
            if(o.price<price){
                break;
            }
            while(o.quantity>0 and orders.head!=-1){
                int h=orders.head;
                Order &ord=pool[h].o;
                if(o.quantity<=ord.quantity){
                    assert(Trades.size()<Trades.capacity() and "more trades than max_trades");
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
                    assert(Trades.size()<Trades.capacity() and "more trades than max_trades");
                    Trades.push_back({o.id,ord.id,ord.price,ord.quantity});
                    o.quantity-=ord.quantity;
                    loc[ord.id]=-1;
                    unlink(orders,h);
                    free_node(h);
                    count_ask--;
                }
            }
            if(orders.head==-1){
                while(asks[top_ask].head==-1 and count_ask>0){
                    top_ask++;
                }
                if(!count_ask){
                    top_ask=max_ticks+1;
                }
            }
            if(o.quantity<=0){
                break;
            }
        }
    }
    else{
        while(count_bid>0){
            auto price=top_bid;
            auto &orders=bids[top_bid];
            if(o.price>price){
                break;
            }
            while(o.quantity>0 and orders.head!=-1){
                int h=orders.head;
                Order &ord=pool[h].o;
                if(o.quantity<=ord.quantity){
                    assert(Trades.size()<Trades.capacity() and "more trades than max_trades");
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
                    assert(Trades.size()<Trades.capacity() and "more trades than max_trades");
                    Trades.push_back({ord.id,o.id,ord.price,ord.quantity});
                    o.quantity-=ord.quantity;
                    loc[ord.id]=-1;
                    unlink(orders,h);
                    free_node(h);
                    count_bid--;
                }
            }
            if(orders.head==-1){
                while(bids[top_bid].head==-1 and count_bid>0){
                    top_bid--;
                }
                if(count_bid==0){
                    top_bid=0;
                }
            }
            if(o.quantity<=0){
                break;
            }
        }
    }
    if(o.quantity>0 and !is_market and tif==0){
        addOrder(o);
    }
    return AddResult::ok;
}
bool OrderBook::cancel(int id){
    if(id<=0 or id>=(int)loc.size() or loc[id]==-1){
        return false;
    }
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
            if(top_bid==price){
                if(count_bid==0){
                    top_bid=0;
                }
                else{
                    while(count_bid>0 and bids[top_bid].head==-1){
                        top_bid--;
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
            if(top_ask==price){
                if(count_ask==0){
                    top_ask=max_ticks+1;
                }
                else{
                    while(count_ask>0 and asks[top_ask].head==-1){
                        top_ask++;
                    }
                }
            }
        }
    }
    loc[id]=-1;
    free_node(i);
    return true;
}
ModifyResult OrderBook::modify(int id,int quantity,long long price){
    if(id<=0 or id>=(int)loc.size() or loc[id]==-1){
        return ModifyResult::not_found;
    }
    if(quantity<=0){
        return ModifyResult::invalid_quantity;
    }
    if(price<1 or price>max_ticks){
        return ModifyResult::invalid_price;
    }
    int i=loc[id];
    Order o=pool[i].o;
    if(o.price==price and quantity<=o.quantity){
        pool[i].o.quantity=quantity;
        return ModifyResult::ok;
    }
    if(o.side==Side::Buy){
        auto &orders=bids[o.price];
        unlink(orders,i);
        count_bid--;
        if(orders.head==-1 and top_bid==o.price){
            if(count_bid==0){
                top_bid=0;
            }
            else{
                while(count_bid>0 and bids[top_bid].head==-1){
                    top_bid--;
                }
            }
        }
    }
    else{
        auto &orders=asks[o.price];
        unlink(orders,i);
        count_ask--;
        if(orders.head==-1 and top_ask==o.price){
            if(count_ask==0){
                top_ask=max_ticks+1;
            }
            else{
                while(count_ask>0 and asks[top_ask].head==-1){
                    top_ask++;
                }
            }
        }
    }
    loc[id]=-1;
    free_node(i);
    o.quantity=quantity;
    o.price=price;
    add(o,false,0);
    return ModifyResult::ok;
}
const vector<Trade>&OrderBook::trades() const{
    return Trades;
}
long long OrderBook::best_bid() const{
    if(count_bid==0){
        return none;
    }
    return top_bid;
}
long long OrderBook::best_ask() const{
    if(count_ask==0){
        return none;
    }
    return top_ask;
}
long long OrderBook::quantity_at(Side side,long long price) const{
    if(price<1 or price>max_ticks){
        return 0;
    }
    const Level &L=(side==Side::Buy?bids[price]:asks[price]);
    long long total=0;
    for(int j=L.head;j!=-1;j=pool[j].next){
        total+=pool[j].o.quantity;
    }
    return total;
}
int OrderBook::orders_at(Side side,long long price) const{
    if(price<1 or price>max_ticks){
        return 0;
    }
    const Level &L=(side==Side::Buy?bids[price]:asks[price]);
    int n=0;
    for(int j=L.head;j!=-1;j=pool[j].next){
        n++;
    }
    return n;
}
long long OrderBook::best_bid_below(long long price) const{
    int seen=0;
    for(long long p=top_bid;p>=1 and seen<count_bid;p--){
        if(p<price and bids[p].head!=-1){
            return p;
        }
        for(int j=bids[p].head;j!=-1;j=pool[j].next){
            seen++;
        }
    }
    return none;
}
long long OrderBook::best_ask_above(long long price) const{
    int seen=0;
    for(long long p=top_ask;p<=max_ticks and seen<count_ask;p++){
        if(p>price and asks[p].head!=-1){
            return p;
        }
        for(int j=asks[p].head;j!=-1;j=pool[j].next){
            seen++;
        }
    }
    return none;
}
void OrderBook::print_book() const{
    cout<<"BIDS:\n";
    for(int i=top_bid;i>=1;i--){
        for(int j=bids[i].head;j!=-1;j=pool[j].next){
            printOrder(pool[j].o);
        }
    }
    cout<<"ASKS:\n";
    for(int i=top_ask;i<=max_ticks;++i){
        for(int j=asks[i].head;j!=-1;j=pool[j].next){
            printOrder(pool[j].o);
        }
    }
}
