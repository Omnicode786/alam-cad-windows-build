// SPDX-License-Identifier: GPL-3.0-or-later
#pragma once

namespace ALAM_CAD::EDITING
{
// Pure proposal policy. All coordinates are integer PCB nanometres, never screen pixels.
struct POINT_NM
{
    int x;
    int y;

    bool operator==( const POINT_NM& aOther ) const { return x == aOther.x && y == aOther.y; }
};

enum class MOVE_STATUS
{
    READY, UNSUPPORTED, WRONG_DOCUMENT, STALE_REVISION, WRONG_ITEM, POSITION_CHANGED,
    INVALID_COORDINATE, NO_CHANGE, ROLLED_BACK
};

// In production these values would have to come from a trusted native editor job. No MCP
// method accepts this object. Nonnil identity is represented by the native resolver's contract.
template<typename ID>
struct TEXT_STATE
{
    ID                 document;
    unsigned long long epoch;
    unsigned long long revision;
    ID                 item;
    POINT_NM           position;
    bool               eligible;   // Exact top-level unlocked/ungrouped PCB_TEXT on F.SilkS.
};

template<typename ID>
struct MOVE
{
    TEXT_STATE<ID> from;
    POINT_NM       to;
};

constexpr bool inside( int aValue, int aLimit )
{
    return -aLimit <= aValue && aValue <= aLimit;
}

// Applies to rehearsal only; caller still needs real approval, an atomic job and native Undo
// before any live publication. Rejection is side-effect free. Never "fix" a stale proposal.
template<typename ID>
MOVE_STATUS Check( const MOVE<ID>& aPlan, const TEXT_STATE<ID>& aNow )
{
    const auto& old = aPlan.from;

    if( !old.eligible || !aNow.eligible || !old.epoch || !old.revision )
        return MOVE_STATUS::UNSUPPORTED;

    if( !( old.document == aNow.document ) || old.epoch != aNow.epoch )
        return MOVE_STATUS::WRONG_DOCUMENT;

    if( old.revision != aNow.revision )
        return MOVE_STATUS::STALE_REVISION;

    if( !( old.item == aNow.item ) )
        return MOVE_STATUS::WRONG_ITEM;

    if( !( old.position == aNow.position ) )
        return MOVE_STATUS::POSITION_CHANGED;

    // A conservative first-operation envelope, not the limits of the PCB engine. Check the
    // coordinates first so subtraction is safe even for hostile full-range int inputs.
    constexpr int limit = 1000000000;  // 1 m either side of the world origin
    constexpr int maxStep = 5000000;   // 5 mm per axis

    if( !inside( old.position.x, limit ) || !inside( old.position.y, limit )
        || !inside( aPlan.to.x, limit ) || !inside( aPlan.to.y, limit ) )
        return MOVE_STATUS::INVALID_COORDINATE;

    if( !inside( aPlan.to.x - old.position.x, maxStep )
        || !inside( aPlan.to.y - old.position.y, maxStep ) )
        return MOVE_STATUS::INVALID_COORDINATE;

    return old.position == aPlan.to ? MOVE_STATUS::NO_CHANGE : MOVE_STATUS::READY;
}
} // namespace ALAM_CAD::EDITING
