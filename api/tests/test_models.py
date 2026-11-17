from seqcarto_core import build_hierarchy, resolve_position

from seqcarto_api.models import (
    Project, ProjectMember, ProjectRole, Sequence, SequenceRevision,
    SourceAsset, SourceProfile, SourceStatus, StructureTag, User, Placement,
)


def test_user_password_hash_roundtrip(session):
    user = User(email="heimo@example.org")
    user.set_password("correct horse battery staple")
    session.add(user)
    session.commit()

    fetched = session.get(User, user.id)
    assert fetched.check_password("correct horse battery staple")
    assert not fetched.check_password("wrong")
    assert fetched.password_hash != "correct horse battery staple"  # never stored raw


def test_project_membership_roles(session):
    owner = User(email="owner@example.org")
    owner.set_password("x")
    reader = User(email="reader@example.org")
    reader.set_password("x")
    project = Project(name="Opera Demo")
    session.add_all([owner, reader, project])
    session.flush()

    session.add(ProjectMember(project_id=project.id, user_id=owner.id, role=ProjectRole.OWNER))
    session.add(ProjectMember(project_id=project.id, user_id=reader.id, role=ProjectRole.READER))
    session.commit()

    fetched = session.get(Project, project.id)
    roles = {m.user.email: m.role for m in fetched.members}
    assert roles["owner@example.org"] == ProjectRole.OWNER
    assert roles["reader@example.org"] == ProjectRole.READER


def test_sequence_with_placements_and_tags_resolves_via_core(session):
    """End-to-end: build a Sequence + SequenceRevision with real
    Placement/StructureTag rows, convert to seqcarto_core types, and
    confirm core's hierarchy/placement math operates correctly on
    data that actually round-tripped through the DB layer -- not just
    on hand-built core objects (already covered in core/tests)."""
    project = Project(name="Demo")
    session.add(project)
    session.flush()

    source = SourceAsset(
        project_id=project.id, profile=SourceProfile.VIDEO, status=SourceStatus.READY,
        original_filename="clip.mp4", length=24000, storage_key="sources/clip.mp4",
    )
    session.add(source)
    session.flush()

    sequence = Sequence(project_id=project.id, title="Clip", profile=SourceProfile.VIDEO)
    session.add(sequence)
    session.flush()

    revision = SequenceRevision(sequence_id=sequence.id)
    session.add(revision)
    session.flush()

    p1 = Placement(revision_id=revision.id, order_index=0, source_id=source.id, source_start=0, source_end=12000)
    p2 = Placement(revision_id=revision.id, order_index=1, source_id=source.id, source_start=12000, source_end=24000)
    t1 = StructureTag(revision_id=revision.id, at=0, level=1, title="Part A")
    t2 = StructureTag(revision_id=revision.id, at=12000, level=1, title="Part B")
    session.add_all([p1, p2, t1, t2])
    session.flush()

    sequence.current_revision_id = revision.id
    session.commit()

    fetched_revision = session.get(SequenceRevision, revision.id)
    core_placements = [p.to_core() for p in fetched_revision.placements]
    core_tags = [t.to_core() for t in fetched_revision.tags]

    resolved = resolve_position(core_placements, 12000)
    assert resolved.source_position == 12000  # second placement starts exactly where the first ends

    sections = build_hierarchy(core_tags, sequence_length=24000)
    titles_by_start = {s.start: s.title for s in sections}
    assert titles_by_start[0] == "Part A"
    assert titles_by_start[12000] == "Part B"
