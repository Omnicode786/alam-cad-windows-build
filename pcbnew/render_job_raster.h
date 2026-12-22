// SPDX-License-Identifier: GPL-3.0-or-later
#pragma once

// RAM ray tracing uses a smaller, packet-aligned buffer inside its logical viewport.
// These helpers apply only to still-image exports. Pixels are sampled, never stretched.
namespace PCB_RENDER_RASTER
{
constexpr int Guard( int aPacket ) { return 2 * ( 4 * aPacket + 4 ); }

constexpr bool CanRender( int aWidth, int aHeight, int aPacket )
{
    if( aWidth <= 0 || aHeight <= 0 || aWidth > 32768 || aHeight > 32768 )
        return false;

    const int guard = Guard( aPacket );
    // The native RAM renderer stores its RGBA byte count in a uint32_t.
    return static_cast<unsigned long long>( aWidth + guard ) * ( aHeight + guard ) <= 0xffffffffULL / 4;
}

constexpr int CropStart( int aStored, int aRequested ) { return ( aStored - aRequested ) / 2; }

// Camera-coordinate position of output pixel zero, including the native centered tile offset.
constexpr int CameraOrigin( int aPhysical, int aStored, int aRequested )
{
    return ( aPhysical - aStored ) / 2 + CropStart( aStored, aRequested );
}

constexpr float SampleNdc( int aPhysicalPixel, int aOrigin, int aRequested )
{
    return 2.0f * ( ( static_cast<float>( aPhysicalPixel - aOrigin ) + 0.5f ) / aRequested ) - 1.0f;
}
}
