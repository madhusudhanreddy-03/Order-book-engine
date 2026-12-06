#pragma once
#include <string>
#include <vector>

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
};
struct Trade{
    int buyOrderId;
    int sellOrderId;
    long long price;
    int quantity;
};
enum class AddResult{
    ok,
    fok_killed,
    invalid_price,
    invalid_quantity
};
enum class ModifyResult{
    ok,
    not_found,
    invalid_price,
    invalid_quantity
};
std::string formatPrice(long long price);

class OrderBook{
public:
    static const long long none=-1;
    OrderBook(int max_id,int max_orders,std::size_t max_trades);
    AddResult add(Order o,bool is_market,int tif);
    bool cancel(int id);
    ModifyResult modify(int id,int quantity,long long price);
    const std::vector<Trade>&trades() const;
    long long best_bid() const;
    long long best_ask() const;
    long long quantity_at(Side side,long long price) const;
    int orders_at(Side side,long long price) const;
    long long best_bid_below(long long price) const;
    long long best_ask_above(long long price) const;
    void print_book() const;
private:
    struct Node{
        Order o;
        int prev;
        int next;
    };
    struct Level{
        int head=-1;
        int tail=-1;
    };
    std::vector<Node>pool;
    int pool_used=0;
    int free_head=-1;
    std::vector<Level>bids;
    std::vector<Level>asks;
    long long top_bid=0;
    long long top_ask=max_ticks+1;
    int count_bid=0;
    int count_ask=0;
    std::vector<int>loc;
    std::vector<Trade>Trades;
    int alloc_node(const Order& o);
    void free_node(int i);
    void push_back(Level& L,int i);
    void unlink(Level& L,int i);
    void addOrder(const Order &o);
    bool fok_fillable(const Order &o) const;
};
