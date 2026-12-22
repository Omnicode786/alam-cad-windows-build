/*
 * SPDX-License-Identifier: GPL-3.0-or-later
 */

#ifndef ALAM_CAD_BRANDING_H
#define ALAM_CAD_BRANDING_H

#include <cmath>
#include <wx/colour.h>
#include <wx/string.h>

namespace ALAM_CAD
{
/**
 * User-facing name only; do not use this for persistence, compatibility, or executable IDs.
 */
inline wxString DisplayName()
{
    return wxS( "ALAM CAD" );
}
/** Add the brand to an already translated UI tool name, never to a serialized identifier. */
inline wxString ToolTitle( const wxString& aTool )
{
    return DisplayName() + wxS( " " ) + aTool;
}

/** Accent reserved for product chrome; do not use for PCB layers, ERC/DRC, or selection. */
inline wxColour AccentOn( const wxColour& aBackground )
{
    const auto linear = []( unsigned char aChannel )
    {
        const double v = aChannel / 255.0;
        return v <= 0.04045 ? v / 12.92 : std::pow( ( v + 0.055 ) / 1.055, 2.4 );
    };
    const auto luminance = [&]( const wxColour& c )
    {
        return 0.2126 * linear( c.Red() ) + 0.7152 * linear( c.Green() ) + 0.0722 * linear( c.Blue() );
    };

    if( !aBackground.IsOk() )
        return aBackground; // invalid colour: retain the system text colour

    const double bg = luminance( aBackground );
    const wxColour forest( 9, 98, 64 ), mint( 111, 234, 173 );
    const double darkContrast = ( bg + 0.05 ) / ( luminance( forest ) + 0.05 );
    const double lightContrast = ( luminance( mint ) + 0.05 ) / ( bg + 0.05 );

    if( darkContrast >= 4.5 || lightContrast >= 4.5 )
        return darkContrast >= lightContrast ? forest : mint;

    return bg >= 0.179 ? wxColour( 0, 0, 0 ) : wxColour( 255, 255, 255 );
}
} // namespace ALAM_CAD

#endif // ALAM_CAD_BRANDING_H
