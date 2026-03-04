"""
DramaBox Downloader — entry point.

Run:    python main.py
"""

import os
import sys

# Make the src/ package directory importable
sys.path.insert(0, os.path.join(os.path.dirname(__file__), "src"))

from dramabox.ui import App

if __name__ == "__main__":
    app = App()
    app.mainloop()
