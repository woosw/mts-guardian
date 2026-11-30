"""claims 검토 우선순위 점수 (claim-anomaly)

Revision ID: a7c3e1f05b21
Revises: 3871c6e9bdb4
Create Date: 2026-11-30
"""
import sqlalchemy as sa
from alembic import op

revision = "a7c3e1f05b21"
down_revision = "3871c6e9bdb4"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.add_column("claims", sa.Column("review_score", sa.Float(), nullable=True))
    op.add_column("claims", sa.Column("review_score_model", sa.String(length=48), nullable=True))
    op.add_column("claims", sa.Column("review_scored_at", sa.DateTime(timezone=True), nullable=True))


def downgrade() -> None:
    op.drop_column("claims", "review_scored_at")
    op.drop_column("claims", "review_score_model")
    op.drop_column("claims", "review_score")
