// SPDX-License-Identifier: GPL-3.0-or-later
#include "silk_fence_v2.h"
using namespace ALAM_CAD::EDITING;

// The no-SDK Windows probe injects a real Structured Exception using /EHa (Clang:
// -fasync-exceptions), so it needs no fake type_info or C++ runtime implementation.
#if defined(_WIN32) && defined(ALAM_SILK_TEST_SEH)
extern "C" __declspec(dllimport) void __stdcall RaiseException( unsigned long, unsigned long,
                                                            unsigned long, const void* );
static void failAfterStep() { RaiseException( 0xE001A1A1, 0, 0, nullptr ); }
#else
static void failAfterStep() { throw 1; }
#endif
struct Plan { unsigned owner, id; };
struct Slot {
    Plan p; bool valid;
    explicit operator bool() const { return valid; }
    Plan* operator->() { return &p; }
    Plan operator*() { return p; }
    void reset() { valid = false; }
};

int main()
{
    if( !SilkStepFits( 0, 0, 5000000, -5000000 ) ) return 1;
    if( SilkStepFits( 0, 0, 0, 0 ) || SilkStepFits( 0, 0, 5000001, 0 ) ) return 2;
    if( SilkStepFits( -9223372036854775807LL-1, 0, 9223372036854775807LL, 0 ) ) return 3;
    if( SilkStepFits( 1000000000, 0, 1000000001, 0 ) ) return 4;
    if( !SilkFenceMatches( 1, 1, 1, 1 ) || SilkFenceMatches( 3, 4, 1, 1 )
        || SilkFenceMatches( 3, 3, 1, 2 ) || SilkFenceMatches( 0, 0, 1, 1 ) ) return 5;
    unsigned long long gen = ~0ULL; AdvanceSilkFence( gen ); AdvanceSilkFence( gen );
    if( gen != 0 ) return 6;
    gen=1; AdvanceSilkFence( gen ); AdvanceSilkFence( gen );
    if( SilkFenceMatches( 1, gen, 1, 1 ) ) return 7; // edit + undo never restores an old fence
    Slot slot{ { 3, 8 }, true }; Plan p{};
    if( TakeSilkPlan( slot, 2u, 8u, p ) || !slot.valid ) return 8;
    if( TakeSilkPlan( slot, 3u, 9u, p ) || !slot.valid ) return 9;
    if( !TakeSilkPlan( slot, 3u, 8u, p ) || p.owner != 3 || p.id != 8 || slot.valid ) return 10;
    if( TakeSilkPlan( slot, 3u, 8u, p ) ) return 11;
    using Phase = SILK_WRITE_PHASE;
    // A callback is a model of native behavior, not a real GUI board or GUI Undo stack.
    for( int mode = 0; mode <= 6; ++mode )
    {
        int seq = 0; auto step=[&](int x){ seq=seq*10+x; };
        auto result=PublishSilkMove(
            [&]{ step(1); if(mode==2) failAfterStep(); return mode!=1 && mode!=6; },
            [&]{ step(2); return mode!=6; },
            [&]{ step(3); if(mode==3) failAfterStep(); },
            [&]{ step(4); if(mode==5) failAfterStep(); return mode!=4; } );
        if( mode==0 && (result!=Phase::COMMITTED || seq!=134) ) return 12;
        if( (mode==1||mode==2) && (result!=Phase::ROLLED_BACK || seq!=12) ) return 13+mode;
        if( mode==3 && (result!=Phase::UNCERTAIN || seq!=13) ) return 16;
        if( (mode==4||mode==5) && (result!=Phase::UNCERTAIN || seq!=134) ) return 17+mode;
        if( mode==6 && (result!=Phase::UNCERTAIN || seq!=12) ) return 23;
    }
    return 0;
}
