"""Iron Fist Court sheet helpers copied from the moved test_riders_lane2 donor.

The donor imported test_review_sw-athletics (still in APP) for its sheet
builder; this copy reuses that APP harness directly. Used by the two kept
Court files.
"""
import importlib

A = importlib.import_module("tests.test_review_sw-athletics")
ME, FOE, ROOT = A.ME, A.FOE, A.ROOT
FAIL, PASS = A.FAIL, A.PASS
IRON_FIST = "tianxia.sphere.iron_fist"
STRIKE = "Unarmed Strike (Iron Fist)"
KIT = A.AXE_KIT
COURT = "TAL_IRON_FIST_COURT_OF_ONE_HUNDRED_FORMS"
FLURRY = "TAL_IRON_FIST_IRON_FIST_FLURRY"
