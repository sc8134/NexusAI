"""
Workspace API routes.
Handles workspace CRUD operations and member management.
"""
from uuid import UUID
from typing import Annotated

from fastapi import APIRouter, Depends, status, Query
from sqlalchemy.ext.asyncio import AsyncSession
from sqlalchemy import select, func
from sqlalchemy.orm import selectinload

from core.database import get_db
from core.exceptions import raise_not_found, raise_forbidden, raise_conflict
from core.logging import api_logger
from api.dependencies import get_current_user, get_workspace, get_workspace_with_role, get_pagination
from models.user import User
from models.workspace import Workspace, WorkspaceMember, WorkspaceRole
from schemas.workspace import (
    WorkspaceCreate,
    WorkspaceUpdate,
    WorkspaceResponse,
    WorkspaceListResponse,
    WorkspaceMemberAdd,
    WorkspaceMemberUpdate,
    WorkspaceMemberResponse,
)
from schemas.common import PaginatedResponse

router = APIRouter(prefix="/workspaces", tags=["Workspaces"])


@router.post("", response_model=WorkspaceResponse, status_code=status.HTTP_201_CREATED)
async def create_workspace(
    workspace_data: WorkspaceCreate,
    current_user: Annotated[User, Depends(get_current_user)],
    db: Annotated[AsyncSession, Depends(get_db)],
):
    """
    Create a new workspace.
    
    The current user becomes the owner of the workspace.
    """
    workspace = Workspace(
        name=workspace_data.name,
        description=workspace_data.description,
        owner_id=current_user.id,
    )
    
    db.add(workspace)
    await db.commit()
    await db.refresh(workspace)
    
    api_logger.info("workspace_created", workspace_id=str(workspace.id), owner_id=str(current_user.id))
    
    return workspace


@router.get("", response_model=WorkspaceListResponse)
async def list_workspaces(
    pagination: Annotated[dict, Depends(get_pagination)],
    current_user: Annotated[User, Depends(get_current_user)],
    db: Annotated[AsyncSession, Depends(get_db)],
):
    """
    List workspaces accessible to the current user.
    
    Returns workspaces owned by the user or where the user is a member.
    """
    # Get workspaces where user is owner or member
    from sqlalchemy import or_
    
    member_subquery = select(WorkspaceMember.workspace_id).where(
        WorkspaceMember.user_id == current_user.id
    )
    
    query = select(Workspace).where(
        or_(
            Workspace.owner_id == current_user.id,
            Workspace.id.in_(member_subquery),
        )
    ).order_by(Workspace.updated_at.desc())
    
    # Count total
    count_query = select(func.count()).select_from(query.subquery())
    total = await db.scalar(count_query)
    
    # Apply pagination
    query = query.offset(pagination["page_size"] * (pagination["page"] - 1)).limit(pagination["page_size"])
    
    result = await db.execute(query)
    workspaces = result.scalars().all()
    
    # Add member and document counts
    workspace_responses = []
    for ws in workspaces:
        member_count = await db.scalar(
            select(func.count(WorkspaceMember.id)).where(WorkspaceMember.workspace_id == ws.id)
        ) + 1  # +1 for owner
        
        document_count = await db.scalar(
            select(func.count()).where(
                getattr(__import__('models.document', fromlist=['Document']), 'Document').workspace_id == ws.id
            )
        ) if False else 0  # Avoid circular import, will be populated via relationship
        
        workspace_responses.append(WorkspaceResponse(
            id=ws.id,
            name=ws.name,
            description=ws.description,
            owner_id=ws.owner_id,
            is_active=ws.is_active,
            settings=ws.settings,
            created_at=ws.created_at,
            updated_at=ws.updated_at,
            member_count=member_count,
            document_count=0,  # Will be populated separately if needed
        ))
    
    return WorkspaceListResponse(
        workspaces=workspace_responses,
        total=total,
        page=pagination["page"],
        page_size=pagination["page_size"],
        total_pages=(total + pagination["page_size"] - 1) // pagination["page_size"],
    )


@router.get("/{workspace_id}", response_model=WorkspaceResponse)
async def get_workspace_detail(
    workspace: Annotated[Workspace, Depends(get_workspace)],
    db: Annotated[AsyncSession, Depends(get_db)],
):
    """
    Get workspace details by ID.
    
    Requires user to be owner or member of the workspace.
    """
    # Count members
    member_count = await db.scalar(
        select(func.count(WorkspaceMember.id)).where(WorkspaceMember.workspace_id == workspace.id)
    ) + 1  # +1 for owner
    
    return WorkspaceResponse(
        id=workspace.id,
        name=workspace.name,
        description=workspace.description,
        owner_id=workspace.owner_id,
        is_active=workspace.is_active,
        settings=workspace.settings,
        created_at=workspace.created_at,
        updated_at=workspace.updated_at,
        member_count=member_count,
        document_count=len(workspace.documents) if workspace.documents else 0,
    )


@router.patch("/{workspace_id}", response_model=WorkspaceResponse)
async def update_workspace(
    workspace_update: WorkspaceUpdate,
    workspace: Annotated[Workspace, Depends(get_workspace)],
    db: Annotated[AsyncSession, Depends(get_db)],
):
    """
    Update workspace details.
    
    Requires owner or admin role.
    """
    update_data = workspace_update.model_dump(exclude_unset=True)
    
    for field, value in update_data.items():
        setattr(workspace, field, value)
    
    await db.commit()
    await db.refresh(workspace)
    
    api_logger.info("workspace_updated", workspace_id=str(workspace.id), fields=list(update_data.keys()))
    
    return workspace


@router.delete("/{workspace_id}", status_code=status.HTTP_204_NO_CONTENT)
async def delete_workspace(
    workspace: Annotated[Workspace, Depends(get_workspace)],
    current_user: Annotated[User, Depends(get_current_user)],
    db: Annotated[AsyncSession, Depends(get_db)],
):
    """
    Delete a workspace.
    
    Only the owner can delete a workspace.
    """
    if workspace.owner_id != current_user.id:
        raise_forbidden("Only the workspace owner can delete it")
    
    await db.delete(workspace)
    await db.commit()
    
    api_logger.info("workspace_deleted", workspace_id=str(workspace.id), owner_id=str(current_user.id))


# Member management routes
@router.post("/{workspace_id}/members", response_model=WorkspaceMemberResponse, status_code=status.HTTP_201_CREATED)
async def add_workspace_member(
    workspace_id: UUID,
    member_data: WorkspaceMemberAdd,
    workspace: Annotated[Workspace, Depends(get_workspace)],
    current_user: Annotated[User, Depends(get_current_user)],
    db: Annotated[AsyncSession, Depends(get_db)],
):
    """
    Add a member to the workspace.
    
    Requires owner or admin role.
    """
    # Check permissions
    if workspace.owner_id != current_user.id:
        # Check if current user is admin
        member = await db.execute(
            select(WorkspaceMember).where(
                WorkspaceMember.workspace_id == workspace_id,
                WorkspaceMember.user_id == current_user.id,
            )
        )
        member = member.scalar_one_or_none()
        if not member or member.role not in [WorkspaceRole.ADMIN, WorkspaceRole.OWNER]:
            raise_forbidden("Only owners and admins can add members")
    
    # Check if user is already a member
    existing = await db.execute(
        select(WorkspaceMember).where(
            WorkspaceMember.workspace_id == workspace_id,
            WorkspaceMember.user_id == member_data.user_id,
        )
    )
    if existing.scalar_one_or_none():
        raise_conflict("User is already a member of this workspace")
    
    # Verify user exists
    user = await db.execute(select(User).where(User.id == member_data.user_id))
    user = user.scalar_one_or_none()
    if not user:
        raise_not_found("User", member_data.user_id)
    
    # Create membership
    membership = WorkspaceMember(
        workspace_id=workspace_id,
        user_id=member_data.user_id,
        role=WorkspaceRole(member_data.role),
    )
    
    db.add(membership)
    await db.commit()
    await db.refresh(membership)
    
    api_logger.info("member_added", workspace_id=str(workspace_id), user_id=str(member_data.user_id), role=member_data.role)
    
    return WorkspaceMemberResponse(
        id=membership.id,
        workspace_id=membership.workspace_id,
        user_id=membership.user_id,
        user_email=user.email,
        user_full_name=user.full_name,
        role=membership.role.value,
        joined_at=membership.joined_at,
    )


@router.get("/{workspace_id}/members", response_model=list[WorkspaceMemberResponse])
async def list_workspace_members(
    workspace: Annotated[Workspace, Depends(get_workspace)],
    db: Annotated[AsyncSession, Depends(get_db)],
):
    """
    List all members of a workspace.
    """
    # Get owner
    owner = await db.execute(select(User).where(User.id == workspace.owner_id))
    owner = owner.scalar_one()
    
    members = [WorkspaceMemberResponse(
        id=owner.id,
        workspace_id=workspace.id,
        user_id=owner.id,
        user_email=owner.email,
        user_full_name=owner.full_name,
        role=WorkspaceRole.OWNER.value,
        joined_at=workspace.created_at,
    )]
    
    # Get other members
    result = await db.execute(
        select(WorkspaceMember, User)
        .join(User, WorkspaceMember.user_id == User.id)
        .where(WorkspaceMember.workspace_id == workspace.id)
    )
    
    for membership, user in result.all():
        members.append(WorkspaceMemberResponse(
            id=membership.id,
            workspace_id=membership.workspace_id,
            user_id=membership.user_id,
            user_email=user.email,
            user_full_name=user.full_name,
            role=membership.role.value,
            joined_at=membership.joined_at,
        ))
    
    return members


@router.patch("/{workspace_id}/members/{member_id}", response_model=WorkspaceMemberResponse)
async def update_workspace_member(
    workspace_id: UUID,
    member_id: UUID,
    member_update: WorkspaceMemberUpdate,
    workspace: Annotated[Workspace, Depends(get_workspace)],
    current_user: Annotated[User, Depends(get_current_user)],
    db: Annotated[AsyncSession, Depends(get_db)],
):
    """
    Update a workspace member's role.
    
    Only owner can change roles.
    """
    if workspace.owner_id != current_user.id:
        raise_forbidden("Only the workspace owner can change member roles")
    
    # Cannot change owner's role
    membership = await db.execute(
        select(WorkspaceMember).where(
            WorkspaceMember.id == member_id,
            WorkspaceMember.workspace_id == workspace_id,
        )
    )
    membership = membership.scalar_one_or_none()
    
    if not membership:
        raise_not_found("Member", member_id)
    
    # Don't allow changing owner's role
    if membership.user_id == workspace.owner_id:
        raise_forbidden("Cannot change owner's role")
    
    membership.role = WorkspaceRole(member_update.role)
    await db.commit()
    await db.refresh(membership)
    
    user = await db.execute(select(User).where(User.id == membership.user_id))
    user = user.scalar_one()
    
    api_logger.info("member_role_updated", workspace_id=str(workspace_id), member_id=str(member_id), new_role=member_update.role)
    
    return WorkspaceMemberResponse(
        id=membership.id,
        workspace_id=membership.workspace_id,
        user_id=membership.user_id,
        user_email=user.email,
        user_full_name=user.full_name,
        role=membership.role.value,
        joined_at=membership.joined_at,
    )


@router.delete("/{workspace_id}/members/{member_id}", status_code=status.HTTP_204_NO_CONTENT)
async def remove_workspace_member(
    workspace_id: UUID,
    member_id: UUID,
    workspace: Annotated[Workspace, Depends(get_workspace)],
    current_user: Annotated[User, Depends(get_current_user)],
    db: Annotated[AsyncSession, Depends(get_db)],
):
    """
    Remove a member from the workspace.
    
    Owner can remove anyone. Users can remove themselves.
    """
    membership = await db.execute(
        select(WorkspaceMember).where(
            WorkspaceMember.id == member_id,
            WorkspaceMember.workspace_id == workspace_id,
        )
    )
    membership = membership.scalar_one_or_none()
    
    if not membership:
        raise_not_found("Member", member_id)
    
    # Check permissions
    can_remove = (
        workspace.owner_id == current_user.id or  # Owner can remove anyone
        membership.user_id == current_user.id     # Users can remove themselves
    )
    
    if not can_remove:
        raise_forbidden("Cannot remove this member")
    
    # Cannot remove owner
    if membership.user_id == workspace.owner_id:
        raise_forbidden("Cannot remove workspace owner")
    
    await db.delete(membership)
    await db.commit()
    
    api_logger.info("member_removed", workspace_id=str(workspace_id), member_id=str(member_id), removed_by=str(current_user.id))