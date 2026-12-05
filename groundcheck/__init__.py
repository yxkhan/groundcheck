"""groundcheck: which parts of an AI answer does the reference document actually support?"""

from .checker import check
from .models import Config, Overall, Report, Verdict

__all__ = ["check", "Config", "Overall", "Report", "Verdict"]
__version__ = "1.0.0"
