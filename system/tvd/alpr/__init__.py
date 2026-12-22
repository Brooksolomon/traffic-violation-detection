"""Number plates (SDD S5).

recognizer.py  plate detector, OCR, and VehiclePlateReader: the plate of one flagged vehicle
video.py       VideoPlateReader: every plate in a whole video (the dashboard's plate-reading mode)
fusion.py      combine the reads of one plate over many frames into one text
grammar.py     Ethiopian plate layouts: validate and repair a read
synth.py       synthetic Ethiopian plates for OCR training
"""
