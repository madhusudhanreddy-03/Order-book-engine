#include <bits/stdc++.h>
#include "orderbook.h"
using namespace std;

int checks=0;
int failures=0;
void expect(const string &name,long long got,long long want){
    checks++;
    if(got!=want){
        failures++;
        cout<<"FAIL "<<name<<": got "<<got<<", expected "<<want<<'\n';
    }
}
void place(OrderBook &ob,int id,Side side,int quantity,long long price){
    if(ob.add(Order{id,side,price,quantity},false,0)!=AddResult::ok){
        failures++;
        cout<<"FAIL could not add order #"<<id<<'\n';
    }
}
int main(){
    OrderBook ob(20,20,40);
    expect("empty bid_below",ob.best_bid_below(max_ticks),OrderBook::none);
    expect("empty ask_above",ob.best_ask_above(0),OrderBook::none);
    expect("empty orders_at",ob.orders_at(Side::Buy,100),0);
    place(ob,1,Side::Buy,10,100);
    place(ob,2,Side::Buy,5,100);
    place(ob,3,Side::Buy,7,98);
    place(ob,4,Side::Sell,4,103);
    place(ob,5,Side::Sell,6,105);
    place(ob,6,Side::Sell,2,105);
    expect("bid_below above top",ob.best_bid_below(max_ticks),100);
    expect("bid_below one above top",ob.best_bid_below(101),100);
    expect("bid_below top",ob.best_bid_below(100),98);
    expect("bid_below inside gap",ob.best_bid_below(99),98);
    expect("bid_below lowest",ob.best_bid_below(98),OrderBook::none);
    expect("bid_below one",ob.best_bid_below(1),OrderBook::none);
    expect("ask_above below top",ob.best_ask_above(0),103);
    expect("ask_above one below top",ob.best_ask_above(102),103);
    expect("ask_above top",ob.best_ask_above(103),105);
    expect("ask_above inside gap",ob.best_ask_above(104),105);
    expect("ask_above highest",ob.best_ask_above(105),OrderBook::none);
    expect("ask_above max",ob.best_ask_above(max_ticks),OrderBook::none);
    expect("orders_at bid 100",ob.orders_at(Side::Buy,100),2);
    expect("orders_at bid 98",ob.orders_at(Side::Buy,98),1);
    expect("orders_at bid 99",ob.orders_at(Side::Buy,99),0);
    expect("orders_at ask 105",ob.orders_at(Side::Sell,105),2);
    expect("orders_at wrong side",ob.orders_at(Side::Sell,100),0);
    expect("orders_at price 0",ob.orders_at(Side::Buy,0),0);
    expect("orders_at above max",ob.orders_at(Side::Sell,max_ticks+1),0);
    ob.cancel(3);
    expect("bid_below after cancel of lower level",ob.best_bid_below(100),OrderBook::none);
    ob.cancel(1);
    expect("orders_at after cancel",ob.orders_at(Side::Buy,100),1);
    expect("bid_below after cancel in level",ob.best_bid_below(101),100);
    place(ob,7,Side::Buy,4,103);
    expect("ask_above after level traded away",ob.best_ask_above(0),105);
    expect("ask_above after level traded away at 103",ob.best_ask_above(103),105);
    expect("orders_at traded level",ob.orders_at(Side::Sell,103),0);
    place(ob,8,Side::Sell,1,105);
    ob.modify(5,3,105);
    expect("orders_at after modify down",ob.orders_at(Side::Sell,105),3);
    ob.modify(6,2,107);
    expect("ask_above after modify to new price",ob.best_ask_above(105),107);
    expect("orders_at after modify away",ob.orders_at(Side::Sell,105),2);
    ob.cancel(2);
    expect("bid_below with no bids",ob.best_bid_below(max_ticks),OrderBook::none);
    if(failures==0){
        cout<<"book_test: all "<<checks<<" checks passed\n";
    }
    else{
        cout<<"book_test: "<<failures<<" of "<<checks<<" checks failed\n";
    }
    return failures==0?0:1;
}
