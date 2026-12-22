// SPDX-License-Identifier: GPL-3.0-or-later
#include "placement_policy_v3.h"
using namespace ALAM_CAD::EDITING;
int main()
{
    if( !Cardinal( -180.0 ) || !Cardinal( 90.0 ) || Cardinal( 1.0 ) || Cardinal( 359.0 ) ) return 1;
    if( NextQuarter( 180,true ) != -90 || NextQuarter( -90,false ) != 180 || CanonicalTurn( -180 ) != 180 ) return 2;
    int a = 90;
    for( int i = 0; i < 4; ++i ) a = NextQuarter( a,true );
    if( a != 90 ) return 3;
    constexpr ReviewRect board{ 100000000,100000000,150000000,140000000 };
    if( !ReviewMargin( board,{101000000,102000000,149000000,139000000} ) ) return 4;
    if( ReviewMargin( board,{100999999,102000000,149000000,139000000} ) ) return 5;
    if( ReviewMargin( board,{101000000,100000000,149000000,139000000} ) ) return 6;
    if( ReviewMargin( board,{105000000,115000000,102000000,116000000} ) ) return 7;
    if( ReviewMargin( {-9223372036854775807LL-1,0,1,1},board ) ) return 8;
    if( !AllowedDirtyChain( false,false,false,0,0,0,0 ) || !AllowedDirtyChain( true,true,true,2,2,1,1 ) ) return 9;
    if( AllowedDirtyChain( true,false,true,2,2,1,1 ) || AllowedDirtyChain( true,true,false,2,2,1,1 ) ) return 10;
    if( AllowedDirtyChain( true,true,true,2,3,1,1 ) || AllowedDirtyChain( true,true,true,2,2,1,2 ) ) return 11;
    if( AllowedDirtyChain( true,true,true,0,0,1,1 ) ) return 12;
    return 0;
}
