"""Store optional Monte Carlo histories separately from adopted plans."""
from alembic import op
import sqlalchemy as sa

revision = 'f2b47d39ac61'
down_revision = 'e8f2a6b0c4d7'
branch_labels = None
depends_on = None


def upgrade():
    op.create_table('monte_carlo_snapshots',
        sa.Column('slot', sa.Integer(), nullable=False),
        sa.Column('id', sa.String(32), primary_key=True),
        sa.Column('portfolio_id', sa.Integer(), sa.ForeignKey('portfolios.id'), nullable=False),
        sa.Column('name', sa.String(160), nullable=False),
        sa.Column('notes', sa.Text(), nullable=False),
        sa.Column('as_of_date', sa.Date(), nullable=False),
        sa.Column('created_at', sa.DateTime(), nullable=False),
        sa.Column('payload_json', sa.Text(), nullable=False),
        sa.Column('checksum', sa.String(64), nullable=False),
        sa.Column('paths_text', sa.Text(), nullable=False),
        sa.UniqueConstraint('portfolio_id', 'slot', name='uq_monte_carlo_slot'),
        sa.CheckConstraint('slot BETWEEN 1 AND 10', name='slot_range'))
    op.create_index('ix_monte_carlo_snapshots_portfolio_id', 'monte_carlo_snapshots', ['portfolio_id'])


def downgrade():
    op.drop_table('monte_carlo_snapshots')
