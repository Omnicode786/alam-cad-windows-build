// SPDX-License-Identifier: GPL-3.0-or-later
// Opt-in qa_pcbnew scenario; operates only on an independently loaded in-memory fixture.
#include "silk_move.h"

#include <boost/test/unit_test.hpp>
#include <board.h>
#include <board_commit.h>
#include <pcb_text.h>
#include <pcbnew_utils/board_file_utils.h>
#include <tool/tool_manager.h>

#include <memory>
#include <optional>
#include <stdexcept>

namespace
{
using namespace ALAM_CAD::EDITING;

enum class REHEARSAL_MODE
{
    READBACK, INJECT_POST_EDIT_FAILURE
};

class DETACHED_REHEARSAL
{
public:
    // No caller-supplied document pointer/path: never adopt a live editor or user project.
    DETACHED_REHEARSAL() :
            m_board( KI_TEST::ReadBoardFromFile( ALAM_EDIT_BASIC_PCB_FIXTURE ) )
    {
        if( !m_board )
            throw std::runtime_error( "Could not load detached PCB fixture" );

        m_mgr.SetEnvironment( m_board.get(), nullptr, nullptr, nullptr, nullptr );
    }

    std::optional<TEXT_STATE<KIID>> Inspect( const KIID& aId ) const
    {
        if( !m_usable )
            return std::nullopt;

        PCB_TEXT* text = lookup( aId );

        if( !text )
            return std::nullopt;

        const VECTOR2I p = text->GetPosition();
        return TEXT_STATE<KIID>{ m_documentInstance, 1, m_revision, aId, { p.x, p.y }, true };
    }

    // QA-only: read the staged native position, then revert, in the same synchronous call.
    // An unexpected native failure invalidates this detached session rather than retrying.
    MOVE_STATUS Rehearse( const MOVE<KIID>& aPlan, std::optional<POINT_NM>& aStaged,
                          REHEARSAL_MODE aMode = REHEARSAL_MODE::READBACK )
    {
        aStaged.reset();
        const auto state = Inspect( aPlan.from.item );

        if( !m_usable || !state )
            return MOVE_STATUS::UNSUPPORTED;

        const auto status = Check( aPlan, *state );

        if( status != MOVE_STATUS::READY )
            return status;

        PCB_TEXT* text = lookup( state->item );
        m_usable = false;
        BOARD_COMMIT txn( &m_mgr, true, false );
        txn.Modify( text );

        if( txn.GetStatus( text ) != CHT_MODIFY )
            throw std::runtime_error( "Native modification was not staged" );

        text->SetPosition( VECTOR2I( aPlan.to.x, aPlan.to.y ) );
        const VECTOR2I staged = text->GetPosition();
        // This test-only failure point fires after the actual mutation, not at preflight.
        const bool postconditionFailed = aMode == REHEARSAL_MODE::INJECT_POST_EDIT_FAILURE;
        txn.Revert();

        if( !txn.Empty() || !lookup( state->item )
            || !( lookup( state->item )->GetPosition()
                  == VECTOR2I( state->position.x, state->position.y ) )
            || !( staged == VECTOR2I( aPlan.to.x, aPlan.to.y ) ) )
        {
            throw std::runtime_error( "Rehearsal readback or revert failed; discard fixture" );
        }

        // This is a session-local fence for this serial QA model. It is NOT a live-editor
        // revision implementation. Even though the artwork was restored, don't reuse a plan.
        ++m_revision;
        m_usable = true;
        if( postconditionFailed )
            return MOVE_STATUS::ROLLED_BACK;

        aStaged = POINT_NM{ staged.x, staged.y };
        return MOVE_STATUS::READY;
    }

private:
    PCB_TEXT* lookup( const KIID& aId ) const
    {
        BOARD_ITEM* item = m_board->ResolveItem( aId, true );

        if( !PCB_TEXT::ClassOf( item ) || item->GetParent() != m_board.get()
            || item->GetLayer() != F_SilkS || item->IsLocked() || item->GetParentGroup()
            || item->GetEditFlags() || item->m_Uuid != aId )
        {
            return nullptr;
        }

        return static_cast<PCB_TEXT*>( item );
    }

    const KIID             m_documentInstance;
    unsigned long long     m_revision = 1;
    bool                   m_usable = true;
    std::unique_ptr<BOARD> m_board;
    TOOL_MANAGER           m_mgr;
};
}

BOOST_AUTO_TEST_SUITE( AlamDetachedSilkMove )

BOOST_AUTO_TEST_CASE( FixturePreviewRehearsalAndRevert )
{
    using namespace ALAM_CAD::EDITING;
    DETACHED_REHEARSAL session;
    const KIID id( "4c71c61d-87af-4aac-a9e4-107a5f2585e7" );
    const auto before = session.Inspect( id );
    BOOST_REQUIRE( before );
    const POINT_NM expected{ 207000000, 140000000 };
    BOOST_CHECK( before->position == expected );
    const MOVE<KIID> proposal{ *before, { 209000000, 140000000 } };

    const auto untouched = session.Inspect( id );
    BOOST_REQUIRE( untouched );
    BOOST_CHECK( untouched->position == expected );
    BOOST_CHECK_EQUAL( before->revision, untouched->revision );

    // Identical files in two opened sessions must NOT authorize moving the other copy.
    DETACHED_REHEARSAL second;
    std::optional<POINT_NM> staged;
    BOOST_CHECK( second.Rehearse( proposal, staged ) == MOVE_STATUS::WRONG_DOCUMENT );
    BOOST_CHECK( !staged );

    BOOST_REQUIRE( session.Rehearse( proposal, staged ) == MOVE_STATUS::READY );
    BOOST_REQUIRE( staged );
    BOOST_CHECK( *staged == proposal.to );

    const auto after = session.Inspect( id );
    BOOST_REQUIRE( after );
    BOOST_CHECK( after->position == expected );
    BOOST_CHECK_GT( after->revision, before->revision );
    BOOST_CHECK( session.Rehearse( proposal, staged ) == MOVE_STATUS::STALE_REVISION );
    BOOST_CHECK( !staged );
}

BOOST_AUTO_TEST_CASE( OverlappingProposalsRejectTheSecondEvenAfterRollback )
{
    using namespace ALAM_CAD::EDITING;
    DETACHED_REHEARSAL session;
    const KIID id( "4c71c61d-87af-4aac-a9e4-107a5f2585e7" );
    const auto before = session.Inspect( id );
    BOOST_REQUIRE( before );
    const MOVE<KIID> first{ *before, { 209000000, 140000000 } };
    const MOVE<KIID> second{ *before, { 204000000, 139000000 } };

    std::optional<POINT_NM> staged;
    BOOST_REQUIRE( session.Rehearse( first, staged, REHEARSAL_MODE::INJECT_POST_EDIT_FAILURE )
                   == MOVE_STATUS::ROLLED_BACK );
    BOOST_CHECK( !staged );
    const auto restored = session.Inspect( id );
    BOOST_REQUIRE( restored );
    BOOST_CHECK( restored->position == before->position );
    BOOST_CHECK_EQUAL( restored->revision, before->revision + 1 );

    // Both requests were valid when made, but the second is no longer current. A
    // rejected candidate cannot create a second Undo/rollback operation or bump our fence.
    BOOST_CHECK( session.Rehearse( second, staged ) == MOVE_STATUS::STALE_REVISION );
    BOOST_CHECK( !staged );
    const auto afterReject = session.Inspect( id );
    BOOST_REQUIRE( afterReject );
    BOOST_CHECK_EQUAL( afterReject->revision, restored->revision );

    const MOVE<KIID> fresh{ *afterReject, second.to };
    BOOST_CHECK( session.Rehearse( fresh, staged ) == MOVE_STATUS::READY );
    BOOST_REQUIRE( staged );
    BOOST_CHECK( *staged == fresh.to );
}

BOOST_AUTO_TEST_CASE( RejectCopperAndBoardEdge )
{
    DETACHED_REHEARSAL session;
    BOOST_CHECK( !session.Inspect( KIID( "6af5e53f-a89d-4628-bdf0-1d744e1ac0ee" ) ) );
    BOOST_CHECK( !session.Inspect( KIID( "7ef29bed-d4ce-40b7-b4ab-066b9f26f18c" ) ) );
}
BOOST_AUTO_TEST_SUITE_END()
