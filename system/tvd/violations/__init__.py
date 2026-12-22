"""Stage 3: the violation rules (SDD S4). One file per violation type.

red_light.py     crossed the stop line while the signal was red
illegal_turn.py  left the junction by an exit its lane does not allow
wrong_way.py     drove against a one-way lane
speeding.py      average speed over a measured zone (screening only)
illegal_stop.py  stood still in a no-stopping zone

base.py   the interface every rule implements
dedup.py  merges repeated flags of one vehicle into one
"""
