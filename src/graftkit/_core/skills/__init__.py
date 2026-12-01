"""Agent skills: one canonical folder per skill, visible to every harness a root serves.

Every skill lives in ``.agents/skills/<name>/``, which most harnesses read natively. A
harness that does not is given one symbolic link per skill in the folder it does read.
"""
