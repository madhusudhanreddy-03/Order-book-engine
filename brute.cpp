#include <bits/stdc++.h>
using namespace std;

// brute force version of the order book.
// this one is slow on purpose. all resting orders (buys and sells together) are kept in one vector
// and for every incoming order we just scan the whole vector to find the best order on the other side.
// it is only used to check main.cpp, both programs must print exactly the same output for any input.
// input/output part is same as main.cpp, only the matching and cancel logic is written separately.

const long long ticks_per_rupee=100;
const long long max_ticks=1000000;

enum class Side{
    Buy,
    Sell
};
struct Order{
    int id;
    Side side;
    long long price;
    int quantity;
    long long arrival;
};
struct Trade{
    int buyOrderId;
    int sellOrderId;
    long long price;
    int quantity;
};

// every order which is still waiting, in the order they arrived
vector<Order>book;
vector<Trade>Trades;
long long arrival_counter=0;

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
        if(!isdigit((unsigned char)c) and c!='.'){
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
        return false;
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
        return false;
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
            return false;
        }
        price=price*10+(c-'0');
    }
    if(cnt==1){
        if(price>LLONG_MAX/10){
            return false;
        }
        price*=10;
    }
    else if(cnt==0){
        if(price>LLONG_MAX/100){
            return false;
        }
        price*=100;
    }
    if(price>max_ticks)
    return false;
    return true;
}
bool validate_order(const string &side_str,int quantity){
    if(quantity<=0){
        return false;
    }
    if(side_str!="BUY" and side_str!="SELL"){
        return false;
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

// returns the index of the best order on the opposite side of o, or -1 if there is none.
// for a buyer the best seller is the cheapest one, for a seller the best buyer is the one paying most.
// if two orders have the same price the one with the smaller arrival number wins, because it has been waiting longer.
int findBest(const Order &o){
    int best=-1;
    for(int i=0;i<(int)book.size();i++){
        if(book[i].side==o.side){
            continue;
        }
        if(best==-1){
            best=i;
            continue;
        }
        bool better=false;
        if(o.side==Side::Buy){
            if(book[i].price<book[best].price){
                better=true;
            }
        }
        else{
            if(book[i].price>book[best].price){
                better=true;
            }
        }
        if(book[i].price==book[best].price and book[i].arrival<book[best].arrival){
            better=true;
        }
        if(better){
            best=i;
        }
    }
    return best;
}

// keep trading with the best order on the other side until o is filled or prices stop crossing.
// trade always happens at the price of the order which was already waiting.
// market orders already come with price LLONG_MAX (buy) or 0 (sell) from main, so the price check never stops them.
void processOrder(Order o,bool is_market,int tif){
    if(tif==2){
        long long avail=0;
        for(auto &b:book){
            if(b.side==o.side){
                continue;
            }
            if(o.side==Side::Buy and b.price<=o.price){
                avail+=b.quantity;
            }
            if(o.side==Side::Sell and b.price>=o.price){
                avail+=b.quantity;
            }
        }
        if(avail<o.quantity){
            cout<<"FOK killed: #"<<o.id<<'\n';
            return;
        }
    }
    while(o.quantity>0){
        int best=findBest(o);
        if(best==-1){
            break;
        }
        if(o.side==Side::Buy and book[best].price>o.price){
            break;
        }
        if(o.side==Side::Sell and book[best].price<o.price){
            break;
        }
        int qty=min(o.quantity,book[best].quantity);
        if(o.side==Side::Buy){
            Trades.push_back({o.id,book[best].id,book[best].price,qty});
        }
        else{
            Trades.push_back({book[best].id,o.id,book[best].price,qty});
        }
        o.quantity-=qty;
        book[best].quantity-=qty;
        if(book[best].quantity==0){
            book.erase(book.begin()+best);
        }
    }
    // only limit orders wait in the book, whatever is left of a market order is dropped
    if(o.quantity>0 and !is_market and tif==0){
        arrival_counter++;
        o.arrival=arrival_counter;
        book.push_back(o);
    }
}

// just search the whole book for that id
void cancelOrder(int id){
    for(int i=0;i<(int)book.size();i++){
        if(book[i].id==id){
            book.erase(book.begin()+i);
            return;
        }
    }
    cout<<"Cancel failed: #"<<id<<" not found\n";
}
void modifyOrder(int id,int quantity,long long price){
    int pos=-1;
    for(int i=0;i<(int)book.size();i++){
        if(book[i].id==id){
            pos=i;
        }
    }
    if(pos==-1){
        cout<<"Modify failed: #"<<id<<" not found\n";
        return;
    }
    if(book[pos].price==price and quantity<=book[pos].quantity){
        book[pos].quantity=quantity;
        return;
    }
    Order o=book[pos];
    book.erase(book.begin()+pos);
    o.quantity=quantity;
    o.price=price;
    processOrder(o,false,0);
}

// main.cpp prints bids from highest price and asks from lowest price,
// and inside the same price the older order first. so we sort the same way here.
bool cmp_bids(const Order &a,const Order &b){
    if(a.price!=b.price){
        return a.price>b.price;
    }
    return a.arrival<b.arrival;
}
bool cmp_asks(const Order &a,const Order &b){
    if(a.price!=b.price){
        return a.price<b.price;
    }
    return a.arrival<b.arrival;
}
void print_book(){
    vector<Order>buys,sells;
    for(auto &o:book){
        if(o.side==Side::Buy){
            buys.push_back(o);
        }
        else{
            sells.push_back(o);
        }
    }
    sort(buys.begin(),buys.end(),cmp_bids);
    sort(sells.begin(),sells.end(),cmp_asks);
    cout<<"BIDS:\n";
    for(auto &o:buys){
        printOrder(o);
    }
    cout<<"ASKS:\n";
    for(auto &o:sells){
        printOrder(o);
    }
}
void printTrades(){
    for(auto &t:Trades){
        string price=formatPrice(t.price);
        cout<<"TRADE buy #"<<t.buyOrderId<<" sell #"<<t.sellOrderId<<" "<<t.quantity<<" @ "<<price<<'\n';
    }
}

int main(){
    ios::sync_with_stdio(false);
    cin.tie(nullptr);

    string line;
    vector<string>words;
    int id_assign=1;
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
            cancelOrder(cancel_id);
            continue;
        }
        if(r==4){
            cout<<"Invalid order\n";
            continue;
        }
        if(r==5){
            modifyOrder(cancel_id,o.quantity,o.price);
            continue;
        }
        if(r==6){
            cout<<"Invalid price\n";
            continue;
        }
        o.id=id_assign;
        id_assign++;
        if(r==2){
            cout<<"Invalid order\n";
        }
        else if(r==3){
            cout<<"Invalid price\n";
        }
        else{
            processOrder(o,is_market,tif);
        }
    }
    printTrades();
    print_book();
}