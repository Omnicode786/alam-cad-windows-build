// SPDX-License-Identifier: GPL-3.0-or-later
// Dependency-free smoke binary. Its exit code is the failing case number (0 = success).
#include "silk_move.h"

int main()
{
    using namespace ALAM_CAD::EDITING;
    using S = MOVE_STATUS;
    const TEXT_STATE<unsigned> start{ 1, 2, 3, 4, { 207000000, 140000000 }, true };
    const MOVE<unsigned> good{ start, { 209000000, 140000000 } };
    if( Check( good, start ) != S::READY ) return 1;
    auto now = start;
    now.document++; if( Check( good, now ) != S::WRONG_DOCUMENT ) return 2;
    now = start; now.epoch++; if( Check( good, now ) != S::WRONG_DOCUMENT ) return 3;
    now = start; now.revision++; if( Check( good, now ) != S::STALE_REVISION ) return 4;
    now = start; now.item++; if( Check( good, now ) != S::WRONG_ITEM ) return 5;
    now = start; now.position.y++; if( Check( good, now ) != S::POSITION_CHANGED ) return 6;
    now = start; now.eligible = false; if( Check( good, now ) != S::UNSUPPORTED ) return 7;
    auto plan = good;
    plan.from.eligible = false; if( Check( plan, start ) != S::UNSUPPORTED ) return 8;
    plan = good; plan.from.epoch = 0; if( Check( plan, start ) != S::UNSUPPORTED ) return 9;
    plan = good; plan.from.revision = 0; if( Check( plan, start ) != S::UNSUPPORTED ) return 10;
    plan = good; plan.to = start.position; if( Check( plan, start ) != S::NO_CHANGE ) return 11;
    plan.to = { -2147483647-1, 0 }; if( Check( plan, start ) != S::INVALID_COORDINATE ) return 12;
    plan.to = { 0, 2147483647 }; if( Check( plan, start ) != S::INVALID_COORDINATE ) return 13;
    plan = good; plan.to.x = start.position.x + 5000001;
    if( Check( plan, start ) != S::INVALID_COORDINATE ) return 14;
    plan = good; plan.to.y = start.position.y - 5000001;
    if( Check( plan, start ) != S::INVALID_COORDINATE ) return 15;
    plan = good; plan.to.y = start.position.y - 5000000;
    if( Check( plan, start ) != S::READY ) return 16;
    plan = good; plan.from.position.x = -2147483647-1;
    if( Check( plan, plan.from ) != S::INVALID_COORDINATE ) return 17;
    // Undo brings the item back to the original position, but cannot revive an old plan.
    now = start; now.revision += 2; if( Check( good, now ) != S::STALE_REVISION ) return 18;
    return 0;
}
