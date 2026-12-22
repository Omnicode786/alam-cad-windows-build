// SPDX-License-Identifier: GPL-3.0-or-later
// Experimental typed PCB-editor IPC handler; compiled only for the explicitly opted-in QA target.
#include "silk_fence_v2.h"

#include <api/api_handler_pcb.h>
#include <board_commit.h>
#include <pcb_edit_frame.h>
#include <pcb_text.h>
#include <footprint.h>
#include <pcb_field.h>
#include <pcb_shape.h>
#include <geometry/shape_poly_set.h>
#include <algorithm>
#include <memory>
#include <project.h>
#include <wx/filename.h>
#include <wx/msgdlg.h>
#include <wx/thread.h>
#include <wx/weakref.h>

namespace
{
using Doc = kiapi::common::types::DocumentSpecifier;
using Msg = kiapi::board::commands::SilkTextMoveResultV2;
using Status = kiapi::board::commands::SilkTextMoveStatusV2;
using Clock = std::chrono::steady_clock;

Msg status( Status code )
{
    Msg answer;
    answer.set_status( code );
    return answer;
}

// Refuse malformed user input before constructing a KIID (the parser supports legacy syntax).
bool canonicalId( const std::string& id )
{
    if( id.size() != 36 || id == "00000000-0000-0000-0000-000000000000" )
        return false;
    for( size_t i = 0; i < id.size(); ++i )
    {
        char c = id[i];
        if( i == 8 || i == 13 || i == 18 || i == 23 )
        {
            if( c != '-' ) return false;
        }
        else if( !( ( c >= '0' && c <= '9' ) || ( c >= 'a' && c <= 'f' ) ) )
            return false;
    }
    return true;
}

// Local operator opt-in, never a path from the write request. Only a matching already-open
// GUI board is eligible. A headless API server is never a substitute for review and Undo.
bool enrolled( PCB_EDIT_FRAME* frame, const Doc& doc,
               const wxString& env = wxS( "ALAM_CAD_V2_SILK_BOARD" ) )
{
    if( !wxIsMainThread() || !frame || frame->IsClosing() || !frame->GetBoard()
        || !frame->IsShownOnScreen() || frame->IsIconized() || !frame->IsEnabled() )
        return false;
    wxString allowed;
    if( !wxGetEnv( env, &allowed ) || allowed.IsEmpty() )
        return false;
    wxFileName boardFile( frame->GetBoard()->GetFileName() );
    wxFileName approved( allowed );
    if( !boardFile.IsAbsolute() || !approved.IsAbsolute() || !approved.FileExists()
        || boardFile.GetExt() != wxS( "kicad_pcb" ) || !approved.SameAs( boardFile ) )
        return false;
    return doc.type() == kiapi::common::types::DOCTYPE_PCB && doc.has_board_filename()
           && doc.board_filename() == boardFile.GetFullName().ToStdString()
           && doc.project().name() == frame->Prj().GetProjectName().ToStdString()
           && doc.project().path() == frame->Prj().GetProjectDirectory().ToStdString();
}

PCB_TEXT* target( BOARD* board, const std::string& id )
{
    if( !canonicalId( id ) )
        return nullptr;
    BOARD_ITEM* it = board->ResolveItem( KIID( id ), true );
    if( !PCB_TEXT::ClassOf( it ) || it->GetParent() != board || it->IsLocked() || it->GetEditFlags()
        || it->GetParentGroup() || it->GetLayer() != F_SilkS || it->m_Uuid.AsStdString() != id )
        return nullptr;
    // Generative tables and zones can acquire additional derived effects in a native commit.
    // Do not make the first narrow QA operation responsible for that state.
    if( !board->Zones().empty() || board->Drawings().size() > 1024 )
        return nullptr;
    for( BOARD_ITEM* drawing : board->Drawings() )
        if( IsGeneratedTableType( drawing->Type() ) )
            return nullptr;
    return static_cast<PCB_TEXT*>( it );
}

std::string bytes( const PCB_TEXT& text )
{
    // Snapshots do not leave this process; compare the entire native BoardText payload.
    kiapi::board::types::BoardText pb;
    text.Serialize( pb );
    return pb.SerializeAsString();
}
} // namespace

HANDLER_RESULT<SilkTextMoveResultV2> API_HANDLER_PCB::previewSilkV2(
        const HANDLER_CONTEXT<PreviewSilkTextMoveV2>& ctx )
{
    using namespace ALAM_CAD::EDITING;
    auto* f = frame();
    if( !enrolled( f, ctx.Request.board() ) )
        return status( STM_V2_NOT_ENROLLED );
    if( m_silkV2ReviewOpen || pcbContext()->IsContentModified() || checkForBusy() || !m_commits.empty() || !m_activeClients.empty()
        || !f->ToolStackIsEmpty() || ( m_footprintV3Plan && Clock::now() < m_footprintV3Plan->expires )
        || ( m_silkV2Plan && Clock::now() < m_silkV2Plan->expires ) )
        return status( STM_V2_BUSY );
    m_silkV2Plan.reset();
    const auto& req = ctx.Request;
    if( ctx.ClientName.empty() || ctx.ClientName.size() > 128 || !req.has_destination() )
        return status( STM_V2_UNSUPPORTED );
    PCB_TEXT* text = target( f->GetBoard(), req.item().value() );
    if( !text ) return status( STM_V2_UNSUPPORTED );
    const auto old = text->GetPosition();
    const auto x = req.destination().x_nm(), y = req.destination().y_nm();
    if( !SilkStepFits( old.x, old.y, x, y ) || !f->AlamSilkEditGeneration()
        || f->GetBoard()->GetTimeStamp() <= 0 )
        return status( STM_V2_UNSUPPORTED );
    SILK_V2_PLAN plan;
    plan.id = KIID().AsStdString(); plan.owner = ctx.ClientName;
    plan.item = req.item().value(); plan.board = req.board(); plan.serialized = bytes( *text );
    if( plan.serialized.empty() || plan.serialized.size() > 65536 ) return status( STM_V2_UNSUPPORTED );
    plan.startX = old.x; plan.startY = old.y; plan.endX = int( x ); plan.endY = int( y );
    plan.stamp = f->GetBoard()->GetTimeStamp(); plan.revision = f->AlamSilkEditGeneration();
    plan.expires = Clock::now() + std::chrono::seconds( 90 );
    Msg out = status( STM_V2_PREVIEW );
    out.set_proposal_id( plan.id ); out.mutable_item()->set_value( plan.item );
    out.mutable_before()->set_x_nm( old.x ); out.mutable_before()->set_y_nm( old.y );
    out.mutable_destination()->CopyFrom( req.destination() ); out.set_observed_revision( plan.revision );
    m_silkV2Plan = std::move( plan );
    return out;
}

HANDLER_RESULT<SilkTextMoveResultV2> API_HANDLER_PCB::applySilkV2(
        const HANDLER_CONTEXT<ApplySilkTextMoveV2>& ctx )
{
    using namespace ALAM_CAD::EDITING;
    if( !wxIsMainThread() || !frame() || frame()->IsClosing() || m_silkV2ReviewOpen )
        return status( STM_V2_BUSY );
    SILK_V2_PLAN plan;
    if( !TakeSilkPlan( m_silkV2Plan, ctx.ClientName, ctx.Request.proposal_id(), plan ) )
        return status( STM_V2_UNKNOWN_OR_CONSUMED );
    wxWeakRef<PCB_EDIT_FRAME> guard( frame() );
    auto check = [&]() -> PCB_TEXT*
    {
        if( !guard || !enrolled( guard.get(), plan.board ) || Clock::now() >= plan.expires
            || pcbContext()->IsContentModified() || checkForBusy() || !m_commits.empty() || !m_activeClients.empty()
            || !guard->ToolStackIsEmpty() || !SilkFenceMatches( plan.revision, guard->AlamSilkEditGeneration(),
                                                                plan.stamp, guard->GetBoard()->GetTimeStamp() ) )
            return nullptr;
        PCB_TEXT* t = target( guard->GetBoard(), plan.item );
        if( !t || t->GetPosition() != VECTOR2I( plan.startX, plan.startY )
            || bytes( *t ) != plan.serialized ) return nullptr;
        return t;
    };
    if( !check() ) return status( STM_V2_STALE );
    // Native confirmation, default NO. Never display arbitrary board-authored text as instructions.
    // The modal loop can process events. Never retain an item pointer or any earlier validation
    // across it. After the native dialog returns we re-resolve the entire state on this GUI thread.
    const auto message = wxString::Format(
        wxS( "Move ONE unlocked front-silkscreen label in this review board?\n\nBoard: %s\nItem: %s\n"
             "From (%d, %d) nm to (%d, %d) nm\n\nThis adds one native edit. It does not save or route the board." ),
        guard->GetBoard()->GetFileName(), wxString::FromUTF8( plan.item ), plan.startX, plan.startY, plan.endX, plan.endY );
    m_silkV2ReviewOpen = true;
    const int answer = wxMessageBox( message, wxS( "ALAM CAD: review one silkscreen move" ),
                                     wxYES_NO | wxNO_DEFAULT | wxICON_QUESTION, guard.get() );
    if( !guard ) return status( STM_V2_STALE );
    m_silkV2ReviewOpen = false;
    if( answer != wxYES ) return status( STM_V2_CANCELLED );
    PCB_TEXT* t = check();
    if( !t ) return status( STM_V2_STALE );
    // No modal UI, event yield, separate request or externally supplied model pointer between
    // the last check and native modification. Stage precisely this item under a GUI transaction.
    kiapi::board::types::BoardText wanted;
    if( !wanted.ParseFromString( plan.serialized ) ) return status( STM_V2_STALE );
    wanted.mutable_text()->mutable_position()->set_x_nm( plan.endX );
    wanted.mutable_text()->mutable_position()->set_y_nm( plan.endY );
    const auto wantedBytes = wanted.SerializeAsString();
    const VECTOR2I dest( plan.endX, plan.endY );
    BOARD_COMMIT txn( guard.get() );
    const auto phase = PublishSilkMove(
        [&] {
            txn.Modify( t );
            if( txn.GetStatus( t ) != CHT_MODIFY ) return false;
            t->SetPosition( dest );
            return bytes( *t ) == wantedBytes;
        },
        [&] {
            txn.Revert();
            auto* restored = target( guard->GetBoard(), plan.item );
            return txn.Empty() && restored && bytes( *restored ) == plan.serialized;
        },
        [&] {
            txn.Push( wxS( "ALAM CAD: move front silkscreen label" ), SKIP_CONNECTIVITY | SKIP_TEARDROPS );
        },
        [&] {
            if( !guard || !enrolled( guard.get(), plan.board ) || txn.PushStagedSideEffects() ) return false;
            auto* after = target( guard->GetBoard(), plan.item );
            return after && bytes( *after ) == wantedBytes && guard->AlamSilkEditGeneration()
                   && guard->AlamSilkEditGeneration() != plan.revision;
        } );
    if( phase == SILK_WRITE_PHASE::ROLLED_BACK ) return status( STM_V2_ROLLED_BACK );
    if( phase != SILK_WRITE_PHASE::COMMITTED ) return status( STM_V2_RECONCILE );
    Msg out = status( STM_V2_COMMITTED );
    out.set_proposal_id( plan.id ); out.mutable_item()->set_value( plan.item );
    out.mutable_before()->set_x_nm( plan.startX ); out.mutable_before()->set_y_nm( plan.startY );
    out.mutable_destination()->set_x_nm( dest.x ); out.mutable_destination()->set_y_nm( dest.y );
    out.set_observed_revision( guard->AlamSilkEditGeneration() );
    return out;
}


#include "placement_policy_v3.h"

namespace
{
using FMsg = kiapi::board::commands::ReviewFootprintResultV3;
using FStat = kiapi::board::commands::ReviewFootprintStatusV3;
using namespace ALAM_CAD::EDITING;

FMsg fstatus( FStat code )
{
    FMsg out; out.set_status( code ); return out;
}

bool footprintEnrolled( PCB_EDIT_FRAME* f, const Doc& doc, const std::string& id )
{
    wxString wanted;
    return canonicalId( id ) && enrolled( f, doc, wxS( "ALAM_CAD_V3_REVIEW_BOARD" ) )
        && wxGetEnv( wxS( "ALAM_CAD_V3_REVIEW_FOOTPRINT" ), &wanted )
        && wanted == wxString::FromUTF8( id );
}

FOOTPRINT* eligibleFp( BOARD* b, const std::string& id )
{
    BOARD_ITEM* it = b->ResolveItem( KIID( id ), true );
    if( !FOOTPRINT::ClassOf( it ) || it->GetParent() != b || it->GetLayer() != F_Cu
        || it->IsLocked() || it->GetParentGroup() || it->GetEditFlags()
        || it->m_Uuid.AsStdString() != id ) return nullptr;
    FOOTPRINT* f = static_cast<FOOTPRINT*>( it );
    if( !f->IsBoardOnly() || !f->Pads().empty() || !f->Zones().empty() || !f->Groups().empty()
        || !f->Constraints().empty() || !f->Points().empty() || !f->Bodies().empty()
        || !f->Models().empty() || !f->GetVariants().empty() || !f->GetEmbeddedFiles()->IsEmpty()
        || f->GetFields().size() != 4 || f->GraphicalItems().empty() || f->GraphicalItems().size() > 8
        || !Cardinal( f->GetOrientationDegrees() ) || !b->Zones().empty()
        || !b->Constraints().empty() || b->Footprints().size() > 128 || b->Drawings().size() > 256 )
        return nullptr;
    const auto allowedLayer = []( PCB_LAYER_ID l ) { return l == F_SilkS || l == F_Fab || l == F_CrtYd; };
    for( PCB_FIELD* field : f->GetFields() )
        if( !field || !field->IsMandatory() || !allowedLayer( field->GetLayer() ) || field->GetEditFlags() )
            return nullptr;
    for( BOARD_ITEM* d : f->GraphicalItems() )
        if( !d || d->Type() != PCB_SHAPE_T || d->GetParent() != f || !allowedLayer( d->GetLayer() )
            || d->IsLocked() || d->GetParentGroup() || d->GetEditFlags() ) return nullptr;
    for( BOARD_ITEM* d : b->Drawings() )
        if( IsGeneratedTableType( d->Type() ) ) return nullptr;
    return f;
}

std::string fullFp( const FOOTPRINT& f )
{
    google::protobuf::Any a;
    f.Serialize( a );
    if( !a.Is<kiapi::board::types::FootprintInstance>() || a.value().size() > 65536 ) return {};
    return a.value();
}

template<typename P> void transformFp( FOOTPRINT& fp, const P& p )
{
    if( p.rotate ) fp.SetOrientationDegrees( p.endAngle );
    else fp.SetPosition( VECTOR2I( p.endX, p.endY ) );
}

bool fitsFixture( BOARD* b, const FOOTPRINT& posed, const FOOTPRINT* original )
{
    SHAPE_POLY_SET poly;
    if( !b->GetBoardPolygonOutlines( poly, false, nullptr, false, true ) || poly.OutlineCount() != 1
        || poly.HoleCount( 0 ) != 0 || poly.VertexCount( 0 ) != 4 ) return false;
    // Prove all four corners and edges of a genuine rectangle; checking just a bounding box
    // would wrongly approve an edit outside concave, diagonal or holed outlines.
    int xmin = poly.CVertex( 0 ).x, xmax = xmin, ymin = poly.CVertex( 0 ).y, ymax = ymin;
    for( int i = 0; i < 4; ++i )
    {
        const auto p = poly.CVertex( i ), q = poly.CVertex( (i+1)%4 );
        if( (p.x == q.x) == (p.y == q.y) ) return false;
        xmin = std::min( xmin, p.x ); xmax = std::max( xmax, p.x );
        ymin = std::min( ymin, p.y ); ymax = std::max( ymax, p.y );
    }
    unsigned corners = 0;
    for( int i = 0; i < 4; ++i )
    {
        const auto p = poly.CVertex( i );
        if( (p.x != xmin && p.x != xmax) || (p.y != ymin && p.y != ymax) ) return false;
        corners |= 1U << ( (p.x == xmax ? 1 : 0) + (p.y == ymax ? 2 : 0) );
    }
    const BOX2I box = posed.GetBoundingBox( true );
    if( corners != 15 || !ReviewMargin( { xmin,ymin,xmax,ymax },
              { box.GetLeft(),box.GetTop(),box.GetRight(),box.GetBottom() } ) ) return false;
    for( FOOTPRINT* other : b->Footprints() )
        if( other != original && box.Intersects( other->GetBoundingBox( true ) ) ) return false;
    for( BOARD_ITEM* d : b->Drawings() )
        if( (d->GetLayer() == F_SilkS || d->GetLayer() == F_Fab || d->GetLayer() == F_CrtYd)
            && box.Intersects( d->GetBoundingBox() ) ) return false;
    return true;
}

template<typename P>
FMsg fresult( FStat code, const P& p, unsigned long long rev )
{
    FMsg r = fstatus( code );
    if( !p.id.empty() ) r.set_proposal_id( p.id );
    r.mutable_item()->set_value( p.item ); r.set_observed_revision( rev );
    auto pose = []( auto* out, int x, int y, int angle ) {
        out->mutable_position()->set_x_nm( x ); out->mutable_position()->set_y_nm( y );
        out->set_degrees( angle );
    };
    pose( r.mutable_before(), p.startX, p.startY, p.startAngle );
    pose( r.mutable_destination(), p.endX, p.endY, p.endAngle );
    return r;
}
}

bool API_HANDLER_PCB::footprintStateUsableV3( const std::string& owner, const std::string& item )
{
    if( !pcbContext()->IsContentModified() ) return true;
    if( !m_lastOwnFootprintV3 ) return false;
    const auto& last = *m_lastOwnFootprintV3;
    const bool same = last.owner == owner && last.item == item
        && footprintEnrolled( frame(), last.board, item );
    auto* fp = same ? eligibleFp( board(), item ) : nullptr;
    return AllowedDirtyChain( true, same, fp && fullFp( *fp ) == last.wanted, last.revision,
                               frame()->AlamSilkEditGeneration(), last.stamp, board()->GetTimeStamp() );
}

HANDLER_RESULT<ReviewFootprintResultV3> API_HANDLER_PCB::inspectFootprintV3(
        const HANDLER_CONTEXT<InspectReviewFootprintV3>& ctx )
{
    const auto& req = ctx.Request;
    if( !footprintEnrolled( frame(), req.board(), req.item().value() ) ) return fstatus( RFP_V3_NOT_ENROLLED );
    if( ctx.ClientName.empty() || ctx.ClientName.size() > 128 || m_silkV2ReviewOpen || checkForBusy()
        || !m_activeClients.empty() || !m_commits.empty() || !frame()->ToolStackIsEmpty()
        || !footprintStateUsableV3( ctx.ClientName, req.item().value() ) ) return fstatus( RFP_V3_BUSY );
    FOOTPRINT* fp = eligibleFp( board(), req.item().value() );
    if( !fp || !frame()->AlamSilkEditGeneration() || board()->GetTimeStamp() <= 0 || !fitsFixture( board(), *fp, fp ) )
        return fstatus( RFP_V3_UNSUPPORTED );
    FOOTPRINT_V3_PLAN p;
    p.item = req.item().value(); p.startX = p.endX = fp->GetPosition().x; p.startY = p.endY = fp->GetPosition().y;
    p.startAngle = p.endAngle = CanonicalTurn( int( fp->GetOrientationDegrees() ) );
    return fresult( RFP_V3_INSPECTED, p, frame()->AlamSilkEditGeneration() );
}

HANDLER_RESULT<ReviewFootprintResultV3> API_HANDLER_PCB::previewFootprintV3(
        const HANDLER_CONTEXT<PreviewReviewFootprintStepV3>& ctx )
{
    using namespace ALAM_CAD::EDITING;
    const auto& req = ctx.Request;
    if( !footprintEnrolled( frame(), req.board(), req.item().value() ) ) return fstatus( RFP_V3_NOT_ENROLLED );
    if( ctx.ClientName.empty() || ctx.ClientName.size() > 128 || m_silkV2ReviewOpen || checkForBusy()
        || !m_activeClients.empty() || !m_commits.empty() || !frame()->ToolStackIsEmpty()
        || ( m_silkV2Plan && Clock::now() < m_silkV2Plan->expires )
        || ( m_footprintV3Plan && Clock::now() < m_footprintV3Plan->expires )
        || !footprintStateUsableV3( ctx.ClientName, req.item().value() ) ) return fstatus( RFP_V3_BUSY );
    m_footprintV3Plan.reset();
    if( !req.expected_revision() || req.expected_revision() != frame()->AlamSilkEditGeneration()
        || board()->GetTimeStamp() <= 0 ) return fstatus( RFP_V3_STALE );
    auto* fp = eligibleFp( board(), req.item().value() );
    if( !fp || !fitsFixture( board(), *fp, fp ) ) return fstatus( RFP_V3_UNSUPPORTED );
    FOOTPRINT_V3_PLAN p;
    p.id = KIID().AsStdString(); p.owner = ctx.ClientName; p.board = req.board(); p.item = req.item().value();
    p.startX = p.endX = fp->GetPosition().x; p.startY = p.endY = fp->GetPosition().y;
    p.startAngle = p.endAngle = CanonicalTurn( int( fp->GetOrientationDegrees() ) );
    p.stamp = board()->GetTimeStamp(); p.revision = frame()->AlamSilkEditGeneration();
    p.expires = Clock::now() + std::chrono::seconds( 90 );
    if( req.has_destination() )
    {
        const auto x = req.destination().x_nm(), y = req.destination().y_nm();
        if( !SilkStepFits( p.startX, p.startY, x, y ) ) return fstatus( RFP_V3_UNSUPPORTED );
        p.endX = int( x ); p.endY = int( y );
    }
    else if( req.has_turn() && ( req.turn() == RFT_V3_PLUS_90 || req.turn() == RFT_V3_MINUS_90 ) )
    {
        p.rotate = true; p.endAngle = NextQuarter( p.startAngle, req.turn() == RFT_V3_PLUS_90 );
    }
    else return fstatus( RFP_V3_UNSUPPORTED );
    // Detach a copy; it is never inserted into the board. No caller-provided design blob.
    FOOTPRINT probe( *fp );
    p.serialized = fullFp( *fp );
    if( p.serialized.empty() || fullFp( probe ) != p.serialized ) return fstatus( RFP_V3_UNSUPPORTED );
    transformFp( probe, p );
    if( !fitsFixture( board(), probe, fp ) ) return fstatus( RFP_V3_UNSUPPORTED );
    p.wanted = fullFp( probe );
    if( p.wanted.empty() || p.wanted == p.serialized ) return fstatus( RFP_V3_UNSUPPORTED );
    auto result = fresult( RFP_V3_PREVIEW, p, p.revision ); m_footprintV3Plan = std::move( p ); return result;
}

HANDLER_RESULT<ReviewFootprintResultV3> API_HANDLER_PCB::applyFootprintV3(
        const HANDLER_CONTEXT<ApplyReviewFootprintStepV3>& ctx )
{
    using namespace ALAM_CAD::EDITING;
    if( !wxIsMainThread() || !frame() || frame()->IsClosing() || m_silkV2ReviewOpen ) return fstatus( RFP_V3_BUSY );
    FOOTPRINT_V3_PLAN p;
    if( !TakeSilkPlan( m_footprintV3Plan,ctx.ClientName,ctx.Request.proposal_id(),p ) )
        return fstatus( RFP_V3_UNKNOWN_OR_CONSUMED );
    wxWeakRef<PCB_EDIT_FRAME> f( frame() );
    auto recheck = [&]() -> FOOTPRINT*
    {
        if( !f || !footprintEnrolled( f.get(),p.board,p.item ) || Clock::now() >= p.expires || checkForBusy()
            || !m_activeClients.empty() || !m_commits.empty() || !f->ToolStackIsEmpty()
            || !SilkFenceMatches( p.revision,f->AlamSilkEditGeneration(),p.stamp,board()->GetTimeStamp() )
            || !footprintStateUsableV3( p.owner,p.item ) ) return nullptr;
        auto* item = eligibleFp( board(),p.item );
        if( !item || fullFp( *item ) != p.serialized || !fitsFixture( board(),*item,item ) ) return nullptr;
        FOOTPRINT detached( *item );
        if( fullFp( detached ) != p.serialized ) return nullptr;
        transformFp( detached,p );
        return fullFp( detached ) == p.wanted && fitsFixture( board(),detached,item ) ? item : nullptr;
    };
    if( !recheck() ) return fstatus( RFP_V3_STALE );
    auto msg = wxString::Format(
        wxS("Approve ONE native %s of the enrolled padless review footprint?\n\nBoard: %s\nItem: %s\n"
            "From (%d, %d) nm at %d deg to (%d, %d) nm at %d deg.\n\nUnsaved; no copper is created."),
        p.rotate ? wxS("rotation") : wxS("move"), f->GetBoard()->GetFileName(), wxString::FromUTF8( p.item ),
        p.startX,p.startY,p.startAngle,p.endX,p.endY,p.endAngle );
    m_silkV2ReviewOpen = true;
    int answer = wxMessageBox( msg,wxS("ALAM CAD: review one footprint step"),wxYES_NO|wxNO_DEFAULT|wxICON_QUESTION,f.get() );
    if( !f ) return fstatus( RFP_V3_STALE );
    m_silkV2ReviewOpen = false;
    if( answer != wxYES ) return fstatus( RFP_V3_CANCELLED );
    FOOTPRINT* fp = recheck(); // Re-resolve everything after nested UI event handling.
    if( !fp ) return fstatus( RFP_V3_STALE );
    m_lastOwnFootprintV3.reset(); // Don't continue an ambiguous dirty sequence.
    BOARD_COMMIT tx( f.get() );
    auto phase = PublishSilkMove(
        [&] {
            tx.Modify( fp );
            if( tx.GetStatus( fp ) != CHT_MODIFY ) return false;
            transformFp( *fp,p ); return fullFp( *fp ) == p.wanted;
        },
        [&] {
            tx.Revert(); auto* restored = eligibleFp( board(),p.item );
            return tx.Empty() && restored && fullFp( *restored ) == p.serialized;
        },
        [&] { // Do not skip Undo, connectivity, teardrops or other native footprint update flags.
            tx.Push( p.rotate ? wxS("ALAM CAD: rotate review footprint") : wxS("ALAM CAD: move review footprint") );
        },
        [&] {
            if( !f || !footprintEnrolled( f.get(),p.board,p.item ) || tx.PushStagedSideEffects()
                || !f->AlamSilkEditGeneration() || f->AlamSilkEditGeneration() == p.revision ) return false;
            auto* after = eligibleFp( board(),p.item );
            return after && fullFp( *after ) == p.wanted && fitsFixture( board(),*after,after );
        } );
    if( phase == SILK_WRITE_PHASE::ROLLED_BACK ) return fstatus( RFP_V3_ROLLED_BACK );
    if( phase != SILK_WRITE_PHASE::COMMITTED ) return fstatus( RFP_V3_RECONCILE );
    p.revision = f->AlamSilkEditGeneration(); p.stamp = board()->GetTimeStamp();
    auto out = fresult( RFP_V3_COMMITTED,p,p.revision ); m_lastOwnFootprintV3 = std::move( p ); return out;
}
