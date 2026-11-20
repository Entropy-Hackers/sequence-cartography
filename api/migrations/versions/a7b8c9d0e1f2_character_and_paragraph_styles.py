"""split named styles into character and paragraph styles

Styles were "text" (one paragraph look) and "clip" (one clip-paragraph
look). Now there are character styles (font, size, bold, ... for text;
clip view and clip size for clips; letter/word spacing in percent) and
paragraph styles (alignment, indent, line spacing, space before/after,
plus a linked default character style). A paragraph references both
(style_id = paragraph style, char_style_id = character style); a clip
feature references a character style.

Data: every old text style becomes a character style plus a paragraph
style of the same name linked to it (paragraphs that used it now use
the paragraph style); every old clip style becomes a character style
(size -> clipSize). Clip features keep only character attributes --
line spacing and indent belong to the paragraph now.

Revision ID: a7b8c9d0e1f2
Revises: f6a7b8c9d0e1
Create Date: 2026-11-20 17:00:00.000000

"""
import uuid

from alembic import op
import sqlalchemy as sa

revision = 'a7b8c9d0e1f2'
down_revision = 'f6a7b8c9d0e1'
branch_labels = None
depends_on = None

PARAGRAPH_KEYS = ("align", "indent", "lineSpacing", "spaceBefore", "spaceAfter")
SEEDED_PARAGRAPHS = {
    "Title": {"spaceBefore": 0, "spaceAfter": 18},
    "H1": {"spaceBefore": 18, "spaceAfter": 9},
    "H2": {"spaceBefore": 15, "spaceAfter": 6},
    "H3": {"spaceBefore": 12, "spaceAfter": 6},
    "H4": {"spaceBefore": 9, "spaceAfter": 3},
    "Text": {"spaceAfter": 15},
}
CLIP_RENAMES = {"ClipOMImage": "Clip", "ClipTiny": "Clip klein", "Motion": "Clip groß"}
CLIP_BASE_GAP_PX = 4

styles = sa.table(
    'paragraph_styles',
    sa.column('id', sa.Uuid()),
    sa.column('sequence_id', sa.Uuid()),
    sa.column('target', sa.String()),
    sa.column('name', sa.String()),
    sa.column('attributes', sa.JSON()),
)
tags = sa.table('structure_tags', sa.column('id', sa.Uuid()), sa.column('style_id', sa.Uuid()), sa.column('style', sa.JSON()))
features = sa.table('features', sa.column('id', sa.Uuid()), sa.column('properties', sa.JSON()))


def _clip_attributes(old: dict) -> dict:
    new = {k: v for k, v in old.items() if k not in ("size", "clipStyle", "clipSpacing", "indent", "lineSpacing", "scale")}
    if "size" in old:
        new["clipSize"] = old["size"]
    if old.get("clipSpacing") is not None:
        new["wordSpacing"] = round(old["clipSpacing"] / CLIP_BASE_GAP_PX * 100)
    return new


def upgrade() -> None:
    op.add_column('structure_tags', sa.Column('char_style_id', sa.Uuid(), nullable=True))
    op.create_foreign_key(
        'fk_structure_tags_char_style_id', 'structure_tags', 'paragraph_styles', ['char_style_id'], ['id'],
        ondelete='SET NULL',
    )

    conn = op.get_bind()
    for row in conn.execute(sa.select(styles)).mappings().all():
        attrs = dict(row['attributes'] or {})
        if row['target'] == 'text':
            char_attrs = {k: v for k, v in attrs.items() if k not in PARAGRAPH_KEYS + ("letterSpacing", "wordSpacing")}
            para_attrs = {k: v for k, v in attrs.items() if k in PARAGRAPH_KEYS}
            para_attrs = {**SEEDED_PARAGRAPHS.get(row['name'], {}), **para_attrs, "charStyleId": str(row['id'])}
            conn.execute(
                styles.update().where(styles.c.id == row['id']).values(target='character', attributes=char_attrs)
            )
            para_id = uuid.uuid4()
            conn.execute(
                styles.insert().values(
                    id=para_id, sequence_id=row['sequence_id'], target='paragraph', name=row['name'], attributes=para_attrs
                )
            )
            conn.execute(tags.update().where(tags.c.style_id == row['id']).values(style_id=para_id))
        elif row['target'] == 'clip':
            conn.execute(
                styles.update()
                .where(styles.c.id == row['id'])
                .values(
                    target='character',
                    name=CLIP_RENAMES.get(row['name'], row['name']),
                    attributes={"clipView": "om", **_clip_attributes(attrs)},
                )
            )

    for row in conn.execute(sa.select(features)).mappings().all():
        props = dict(row['properties'] or {})
        conn.execute(features.update().where(features.c.id == row['id']).values(properties=_clip_attributes(props)))

    # letter/word spacing are percentages now (100 = normal); old px values go
    for row in conn.execute(sa.select(tags.c.id, tags.c.style)).mappings().all():
        style = dict(row['style'] or {})
        if "letterSpacing" in style or "wordSpacing" in style:
            style.pop("letterSpacing", None)
            style.pop("wordSpacing", None)
            conn.execute(tags.update().where(tags.c.id == row['id']).values(style=style))


def downgrade() -> None:
    # Structure only; the style data conversion is not reversed.
    op.drop_constraint('fk_structure_tags_char_style_id', 'structure_tags', type_='foreignkey')
    op.drop_column('structure_tags', 'char_style_id')
