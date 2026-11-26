"""Import every model module so Base.metadata is complete before
Alembic autogenerate or create_all runs, and so relationship() string
references resolve."""

from .base import Base
from .user import User
from .project import Project, ProjectMember, ProjectRole
from .source import SourceAsset, SourceDerivative, SourcePart, SourceProfile, SourceStatus, DerivativeKind
from .analysis import AnalysisRun, Suggestion, AnalysisStatus
from .sequence import Sequence, SequenceRevision, Placement, StructureTag, Feature, ParagraphStyle
from .workshop import WorkshopForm

__all__ = [
    "Base",
    "User",
    "Project", "ProjectMember", "ProjectRole",
    "SourceAsset", "SourceDerivative", "SourcePart", "SourceProfile", "SourceStatus", "DerivativeKind",
    "AnalysisRun", "Suggestion", "AnalysisStatus",
    "Sequence", "SequenceRevision", "Placement", "StructureTag", "Feature", "ParagraphStyle",
    "WorkshopForm",
]
