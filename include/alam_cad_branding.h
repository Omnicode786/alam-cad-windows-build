/*
 * SPDX-License-Identifier: GPL-3.0-or-later
 */

#ifndef ALAM_CAD_BRANDING_H
#define ALAM_CAD_BRANDING_H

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
} // namespace ALAM_CAD

#endif // ALAM_CAD_BRANDING_H
