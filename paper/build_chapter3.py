"""Compatibility entry point for the corrected chapter 3 builder.

The Markdown source is authoritative. It does not relabel archived field
solutions as results from the corrected excitation model.
"""
from build_member_a_chapters import build_chapter

if __name__ == '__main__':
    build_chapter(3)
