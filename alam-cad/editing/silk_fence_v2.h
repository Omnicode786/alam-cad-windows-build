// SPDX-License-Identifier: GPL-3.0-or-later
#pragma once

namespace ALAM_CAD::EDITING
{
// Public only for QA; no board revision is transmitted as an authority to write.
constexpr void AdvanceSilkFence( unsigned long long& aFence )
{
    if( aFence != 0 )
        ++aFence; // Saturate at an invalid zero on wrap; never resurrect ancient tickets.
}

constexpr bool SilkCoordFits( long long aNm )
{
    return aNm >= -1000000000LL && aNm <= 1000000000LL;
}

constexpr bool SilkStepFits( long long x0, long long y0, long long x1, long long y1 )
{
    if( !SilkCoordFits( x0 ) || !SilkCoordFits( y0 ) || !SilkCoordFits( x1 ) || !SilkCoordFits( y1 ) )
        return false;
    const auto dx = x1 - x0, dy = y1 - y0; // Subtraction only after bounding all wire I64 inputs.
    return ( dx || dy ) && dx >= -5000000 && dx <= 5000000 && dy >= -5000000 && dy <= 5000000;
}

constexpr bool SilkFenceMatches( unsigned long long before, unsigned long long now,
                                 int beforeStamp, int stamp )
{
    return before != 0 && before == now && beforeStamp > 0 && beforeStamp == stamp;
}

enum class SILK_WRITE_PHASE { COMMITTED, ROLLED_BACK, UNCERTAIN };

// An unrelated client cannot destroy someone else's proposal. A matching proposal is consumed
// before opening a modal or mutating; even a refused or uncertain apply cannot be replayed.
template<typename Slot, typename Key, typename Plan>
bool TakeSilkPlan( Slot& pending, const Key& owner, const Key& id, Plan& taken )
{
    if( !pending || pending->owner != owner || pending->id != id )
        return false;
    taken = *pending;
    pending.reset();
    return true;
}

// Bind native staging, rollback verification, push and final readback in this order. After
// push has been entered an exception is ambiguous; never undo someone else's subsequent edit.
template<typename Stage, typename Revert, typename Push, typename Verify>
SILK_WRITE_PHASE PublishSilkMove( Stage stage, Revert revert, Push push, Verify verify )
{
    bool ready = false;
    try { ready = stage(); } catch( ... ) { ready = false; }
    if( !ready )
    {
        try { if( revert() ) return SILK_WRITE_PHASE::ROLLED_BACK; } catch( ... ) { }
        return SILK_WRITE_PHASE::UNCERTAIN;
    }
    try
    {
        push();
        if( verify() ) return SILK_WRITE_PHASE::COMMITTED;
    }
    catch( ... ) { }
    return SILK_WRITE_PHASE::UNCERTAIN;
}
} // namespace ALAM_CAD::EDITING
