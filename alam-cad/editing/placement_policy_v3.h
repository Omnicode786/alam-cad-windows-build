// SPDX-License-Identifier: GPL-3.0-or-later
#pragma once
#include "silk_fence_v2.h"

namespace ALAM_CAD::EDITING
{
constexpr bool Cardinal( double degrees )
{
    return degrees == -180 || degrees == -90 || degrees == 0 || degrees == 90 || degrees == 180;
}
constexpr int CanonicalTurn( int a )
{
    return a == -180 ? 180 : a;
}
constexpr int NextQuarter( int a, bool plus )
{
    const int t = a + ( plus ? 90 : -90 );
    return t > 180 ? t - 360 : t <= -180 ? t + 360 : t;
}
struct ReviewRect { long long l, t, r, b; };
constexpr bool RectSupported( ReviewRect a )
{
    return SilkCoordFits( a.l ) && SilkCoordFits( a.t ) && SilkCoordFits( a.r )
        && SilkCoordFits( a.b ) && a.r > a.l && a.b > a.t;
}
// Strict containment inside a proven axis-aligned, hole-free rectangle. Native BBoxes include
// the board graphics stroke and fields. This is a placement guard, NOT a rule-engine DRC.
constexpr bool ReviewMargin( ReviewRect outline, ReviewRect proposed )
{
    constexpr long long margin = 1000000; // QA clearance from real board edge, in nm.
    return RectSupported( outline ) && RectSupported( proposed )
        && proposed.l >= outline.l + margin && proposed.r <= outline.r - margin
        && proposed.t >= outline.t + margin && proposed.b <= outline.b - margin;
}
constexpr bool AllowedDirtyChain( bool dirty, bool sameOwnerAndTarget, bool bytesMatch,
                                   unsigned long long lastRevision, unsigned long long revision,
                                   int oldStamp, int stamp )
{
    return !dirty || ( sameOwnerAndTarget && bytesMatch
                        && SilkFenceMatches( lastRevision, revision, oldStamp, stamp ) );
}
}
