// Local IPC worker. One batch in, one line of deterministic features out.
#include <algorithm>
#include <cstdint>
#include <deque>
#include <iostream>
#include <sstream>
#include <utility>

// Index each spread once. The front holds the highest spread in the window.
template <std::size_t Window>
class RollingMax {
    static_assert(Window > 0);
    std::deque<std::pair<std::int64_t, std::int64_t>> entries;
public:
    std::int64_t push(std::int64_t seq, std::int64_t value) {
        while (!entries.empty() && seq - entries.front().first >= static_cast<std::int64_t>(Window))
            entries.pop_front();
        while (!entries.empty() && entries.back().second <= value)
            entries.pop_back();
        entries.emplace_back(seq, value);
        return entries.front().second;
    }
};

int main() {
    std::ios::sync_with_stdio(false);
    std::cin.tie(nullptr);
    RollingMax<32> spreads;
    std::int64_t last = 0;
    int count;
    while (std::cin >> count) {
        if (count < 1 || count > 4096) return 2;
        std::ostringstream batch;
        for (int i = 0; i < count; ++i) {
            std::int64_t seq, bid, ask, bsize, asize;
            if (!(std::cin >> seq >> bid >> ask >> bsize >> asize)
                || seq != last + 1 || bid < 1 || ask < bid || ask > 1000000000
                || std::min(bsize, asize) < 0 || std::max(bsize, asize) > 1000000000) return 2;
            last = seq;
            // Twice the midpoint preserves half-cents. Depth imbalance is signed.
            batch << seq << ' ' << bid + ask << ' ' << bsize - asize << ' '
                  << spreads.push(seq, ask - bid) << ' ';
        }
        std::cout << batch.str() << '\n' << std::flush;
    }
    return std::cin.eof() ? 0 : 2;
}
