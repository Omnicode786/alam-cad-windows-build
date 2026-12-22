// SPDX-License-Identifier: GPL-3.0-or-later
// Dependency-free test of the production viewport helper. Compile with C++17 or newer.
#include "../../../pcbnew/render_job_raster.h"

namespace R = PCB_RENDER_RASTER;

static_assert( !R::CanRender( 0, 10, 8 ) && !R::CanRender( 10, -1, 8 ) );
static_assert( R::CanRender( 1, 1, 8 ) && R::CanRender( 3840, 2160, 8 ) );
static_assert( !R::CanRender( 32768, 32768, 8 ) && !R::CanRender( 2147483647, 3, 8 ) );

// Derivation at pinned base: fast preview tiles start every 28 px while origin < W-36;
// the true framebuffer is the aligned last coordinate plus 32.
static int actual_size( int physical )
{
    const int last = ( physical - 36 - 1 ) / 28 * 28;
    return ( last + 32 ) & ~7;
}

extern "C" int alam_raster_policy_test()
{
    if( actual_size(640) != 616 || actual_size(480) != 448
        || actual_size(1024) != 1008 || actual_size(768) != 760 )
        return 1;

    for( int size = 1; size <= 32768; ++size )
    {
        const int physical = size + R::Guard( 8 );
        const int stored = actual_size( physical );
        const int crop = R::CropStart( stored, size );
        const int origin = R::CameraOrigin( physical, stored, size );
        if( stored < size || stored > physical || crop < 0 || crop + size > stored
            || origin != ( physical - stored ) / 2 + crop )
            return 2;

        const int sample[5] = { 0, size/4, size/2, 3*size/4, size - 1 };
        for( int i : sample )
        {
            const double native = ( ( (double)i + 0.5 ) / size ) * 2.0 - 1.0;
            const double error = R::SampleNdc( origin + i, origin, size ) - native;
            if( error < -0.0000002 || error > 0.0000002 )
                return 3;
        }
    }
    return 0;
}

#ifdef ALAM_NO_CRT_FIXTURE
extern "C" { int _fltused = 0; }
#else
int main() { return alam_raster_policy_test(); }
#endif
