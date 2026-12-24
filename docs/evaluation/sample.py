"""Small documents with a known answer: (line, ID of the requirement it belongs to, or None)."""

WITH_IDS = [
    ("Emergency braking system", None),
    ("This document describes the braking functions of the vehicle.", None),
    ("REQ-001: The system shall brake when an obstacle is closer than 10 m.", "REQ-001"),
    ("The braking command is sent in at most 0.15 seconds.", "REQ-001"),
    ("REQ-002: The driver shall be able to cancel the braking.", "REQ-002"),
    ("FSR-1.2: A sensor failure shall be detected within 100 ms.", "FSR-1.2"),
    ("Failures are stored with ISO 14229 codes.", "FSR-1.2"),
    ("HMI-7: The display should show a warning before braking.", "HMI-7"),
    ("DIAG-042: The last ten failures shall be stored.", "DIAG-042"),
    ("Messages are protected with AES-256.", "DIAG-042"),
    ("NFR-3: The software may be updated remotely.", "NFR-3"),
    ("As stated in REQ-001, obstacles include pedestrians.", "NFR-3"),
]

SECTIONS = [
    ("4 Lighting", None),
    ("4.1.1 The lamps shall switch on at nightfall.", "4.1.1"),
    ("The threshold is 2.5 lux.", "4.1.1"),
    ("4.1.2 The lamps shall switch off after 30 s.", "4.1.2"),
    ("4.1.3 The driver may force the lamps on.", "4.1.3"),
    ("4.2.1 A failed lamp shall be reported.", "4.2.1"),
]

WITHOUT_IDS = [
    ("Parking assistance", None),
    ("The system shall measure the distance to the nearest obstacle.", "AUTO-0001"),
    ("It works up to 15 km/h.", "AUTO-0001"),
    ("A sound shall warn the driver when the distance is short.", "AUTO-0002"),
    ("The driver should be able to change the volume.", "AUTO-0003"),
    ("The camera image must appear within one second.", "AUTO-0004"),
]

DOCUMENTS = {"ids": WITH_IDS, "sections": SECTIONS, "none": WITHOUT_IDS}
