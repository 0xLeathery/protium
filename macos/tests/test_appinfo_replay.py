"""Anonymised #102/#103 regression. No Steam installation or downloads required.

The listing supplies 158 filenames, byte lengths and last-write minutes. Each
minute has a single successful write in the log, so use its second. The binary
contents, app identifiers and per-file record counts are synthetic. The latest
read reported 263 apps. The final 3-file write leaves that count unchanged in
this model, which is one possible reconstruction, with no player data.
"""
import hashlib
import os
import time
from pathlib import Path
from unittest import mock

if __package__:
    from . import test_appinfo as fixtures
else:
    import test_appinfo as fixtures


# Write line -> (hex slot, byte length, simulated records) for files whose
# last visible timestamp is from that write. Some writes were superseded.
FILES = {
    41: (
        (0x00, 1137, 1), (0x04, 601, 1), (0x06, 924, 1), (0x07, 881, 1), (0x0f, 941, 1), (0x10, 2565, 2),
        (0x11, 6421, 2), (0x12, 1781, 2), (0x13, 2213, 2), (0x14, 611, 1), (0x15, 1311, 1), (0x16, 876, 1),
        (0x17, 1071, 1), (0x18, 1150, 1), (0x19, 1781, 2), (0x1a, 6574, 2), (0x1c, 195, 1),
        (0x20, 14198, 2), (0x21, 3897, 2), (0x24, 430, 1), (0x25, 2506, 2), (0x26, 3362, 2),
        (0x28, 519, 1), (0x29, 1168, 1), (0x2c, 1955, 2), (0x32, 496, 1), (0x36, 4008, 2), (0x37, 2207, 2),
        (0x38, 1837, 2), (0x39, 11540, 2), (0x3b, 1261, 1), (0x3c, 841, 1), (0x3d, 4475, 2),
        (0x3e, 1542, 1), (0x40, 2042, 2), (0x43, 1975, 2), (0x44, 833, 1), (0x46, 4436, 2),
        (0x47, 11107, 2), (0x4d, 4945, 2), (0x53, 4191, 2), (0x54, 9300, 2), (0x55, 2087, 2),
        (0x56, 3128, 2), (0x59, 456, 1), (0x5a, 926, 1), (0x5c, 3859, 2), (0x5d, 2965, 2), (0x5f, 6077, 2),
        (0x60, 1347, 1), (0x62, 10658, 2), (0x63, 3342, 2), (0x64, 2107, 2), (0x65, 657, 1),
        (0x67, 1767, 1), (0x69, 1789, 2), (0x6b, 1190, 1), (0x6c, 6711, 2), (0x6e, 8013, 2),
        (0x6f, 990, 1), (0x71, 930, 1), (0x73, 4170, 2), (0x76, 7403, 2), (0x78, 8506, 2), (0x7b, 775, 1),
        (0x7d, 3448, 2), (0x7f, 1330, 1), (0x83, 18806, 2), (0x84, 2472, 2), (0x87, 630, 1),
        (0x88, 1838, 2), (0x89, 3161, 2), (0x8a, 1972, 2), (0x8b, 640, 1), (0x8c, 1800, 2),
        (0x8d, 1586, 1), (0x91, 10607, 2), (0x93, 1858, 2), (0x94, 848, 1), (0x95, 1106, 1),
        (0x96, 3611, 2), (0x97, 5088, 2), (0x9b, 1030, 1), (0x9c, 1022, 1), (0x9d, 1524, 1),
        (0xa0, 6125, 2), (0xa3, 12223, 2), (0xa4, 1569, 1), (0xa7, 6419, 2), (0xa8, 943, 1),
        (0xa9, 3972, 2), (0xac, 1870, 2), (0xaf, 908, 1), (0xb8, 2078, 2), (0xb9, 1144, 1), (0xba, 481, 1),
        (0xbb, 6667, 2), (0xbc, 3670, 2), (0xbd, 10361, 2), (0xbe, 2263, 2), (0xbf, 2466, 2),
        (0xc0, 2510, 2), (0xc3, 1492, 1), (0xc4, 11837, 2), (0xc8, 7449, 2), (0xc9, 442, 1),
        (0xca, 929, 1), (0xcc, 465, 1), (0xcd, 195, 1), (0xce, 1128, 1), (0xd0, 811, 1), (0xd2, 4604, 2),
        (0xd4, 5169, 2), (0xd6, 1797, 2), (0xd8, 264, 1), (0xd9, 6942, 2), (0xde, 999, 1),
        (0xdf, 12875, 2), (0xe0, 1029, 1), (0xe2, 2090, 2), (0xe6, 2651, 2), (0xe9, 2270, 2),
        (0xec, 1531, 1), (0xef, 11226, 2), (0xf0, 6974, 2), (0xf4, 16827, 2), (0xf5, 3737, 2),
        (0xf6, 1141, 1), (0xf8, 2474, 2), (0xf9, 9138, 2), (0xfc, 2222, 2), (0xff, 1403, 1),
    ),
    51: (
        (0xae, 2434, 2),
    ),
    64: (
        (0x7e, 52798, 4),
    ),
    154: (
        (0x0e, 1894, 1),
    ),
    253: (
        (0xa1, 19996, 2),
    ),
    445: (
        (0x2d, 8563, 2), (0x3f, 8350, 1), (0x72, 11348, 2), (0x8e, 2122, 1),
    ),
    481: (
        (0x0b, 4528, 2), (0x27, 7173, 3), (0x2e, 21394, 3), (0x34, 3298, 2), (0x41, 5786, 2),
        (0x5b, 1829, 2), (0x6d, 8455, 3), (0x74, 2503, 2), (0x7a, 1781, 1), (0xb6, 7677, 3),
        (0xc1, 2265, 2), (0xc2, 1631, 1), (0xc7, 2412, 2), (0xdc, 14659, 3), (0xfd, 3901, 2),
    ),
    500: (
        (0x05, 2901, 2), (0x35, 6914, 2), (0xf3, 3048, 2),
    ),
}


# Each row gives the original line, seconds since the first start and any
# variable fields in the template. Keep the blank lines, CRLFs and event
# ordering. Use dummy IDs and change numbers instead of the player's values.
EVENTS = (
    ("Client version: 1797451042", (
        (3, 0), (67, 1370), (80, 1677), (93, 1830), (106, 1932), (119, 2130), (140, 24264), (157, 26284),
        (174, 26788), (187, 27172), (200, 27321), (213, 27439), (226, 27693), (240, 28461), (256, 28554),
        (269, 28759), (282, 28825), (295, 28921), (308, 28984), (321, 29040), (334, 29088), (347, 29390),
        (363, 29429), (376, 29608), (389, 29862), (402, 29933), (415, 30747), (431, 63305), (459, 69606),
        (484, 84850),
    )),
    ("CPackageInfoCacheReadFromDiskThread loaded %d packages in %d milliseconds", (
        (4, 0, 0, 0), (68, 1370, 29, 0), (81, 1677, 29, 0), (94, 1830, 29, 4), (107, 1932, 29, 10),
        (120, 2130, 29, 0), (141, 24264, 29, 0), (158, 26284, 29, 8), (175, 26788, 29, 8),
        (188, 27172, 29, 9), (201, 27321, 29, 8), (214, 27439, 29, 9), (227, 27693, 29, 9),
        (241, 28461, 29, 9), (257, 28554, 29, 8), (270, 28759, 29, 0), (283, 28825, 29, 8),
        (296, 28921, 29, 10), (309, 28984, 29, 8), (322, 29040, 29, 9), (335, 29088, 29, 10),
        (348, 29390, 29, 0), (364, 29429, 29, 11), (377, 29608, 29, 9), (390, 29862, 29, 10),
        (403, 29933, 29, 10), (416, 30747, 29, 0), (432, 63305, 29, 0), (460, 69606, 29, 3),
        (485, 84850, 29, 8),
    )),
    ("CAppInfoCacheReadFromDiskThread took %d milliseconds to initialize", (
        (5, 0, 0), (70, 1370, 6), (83, 1677, 6), (96, 1830, 16), (109, 1932, 11), (122, 2130, 7),
        (143, 24264, 4), (160, 26284, 8), (177, 26788, 8), (190, 27172, 9), (203, 27321, 9),
        (216, 27439, 9), (229, 27693, 9), (243, 28461, 9), (259, 28554, 9), (272, 28759, 8),
        (285, 28825, 9), (298, 28921, 10), (311, 28984, 8), (324, 29040, 9), (337, 29088, 10),
        (350, 29390, 7), (366, 29429, 11), (379, 29608, 9), (392, 29862, 10), (405, 29933, 10),
        (418, 30747, 6), (434, 63305, 5), (462, 69606, 7), (487, 84850, 8),
    )),
    ("Packages changed: force all", (
        (6, 4), (130, 6296), (147, 24267), (164, 26285), (438, 63307), (474, 78355), (493, 84852),
    )),
    ("Apps changed: force all", (
        (7, 4), (131, 6296), (148, 24267), (439, 63307), (475, 78355), (494, 84852),
    )),
    ("Change number 1->2, apps: 0/0, packages: 0/0", (
        (8, 4), (55, 891), (74, 1445), (87, 1679), (100, 1835), (113, 1934), (126, 2135), (132, 6296),
        (136, 7280), (137, 8195), (149, 24267), (166, 26285), (181, 26789), (194, 27174), (207, 27322),
        (220, 27442), (234, 27695), (248, 28463), (263, 28556), (276, 28761), (289, 28827), (302, 28923),
        (315, 28986), (328, 29043), (341, 29090), (355, 29393), (370, 29431), (383, 29675), (396, 29864),
        (409, 29935), (423, 30749), (440, 63307), (447, 63434), (448, 64245), (449, 65234), (451, 66097),
        (454, 66976), (455, 67788), (456, 68697), (468, 69608), (472, 70432), (473, 71367), (476, 78355),
        (495, 84852),
    )),
    ("Requesting %d apps, %d packages (meta data, %d prev attempts, expected %d KB)", (
        (9, 4, 1, 29, 1024, 1), (13, 4, 233, 0, 1024, 10), (20, 9, 1, 0, 0, 0), (32, 9, 27, 0, 0, 1),
        (38, 12, 1, 0, 0, 0), (43, 397, 1, 0, 0, 0), (47, 401, 1, 0, 0, 0), (53, 829, 1, 0, 0, 0),
        (56, 1332, 1, 0, 0, 0), (61, 1334, 1, 0, 0, 0), (75, 1445, 7, 0, 0, 0), (88, 1679, 7, 0, 0, 0),
        (101, 1835, 7, 0, 0, 0), (114, 1934, 7, 0, 0, 0), (127, 2135, 7, 0, 0, 0),
        (133, 6296, 263, 29, 0, 13), (150, 24267, 263, 29, 0, 13), (167, 26285, 10, 29, 0, 1),
        (182, 26789, 7, 0, 0, 0), (195, 27174, 7, 0, 0, 0), (208, 27322, 7, 0, 0, 0),
        (221, 27442, 7, 0, 0, 0), (235, 27695, 8, 0, 0, 0), (249, 28463, 8, 0, 0, 0),
        (264, 28556, 7, 0, 0, 0), (277, 28761, 7, 0, 0, 0), (290, 28827, 7, 0, 0, 0),
        (303, 28923, 7, 0, 0, 0), (316, 28986, 7, 0, 0, 0), (329, 29043, 7, 0, 0, 0),
        (342, 29090, 7, 0, 0, 0), (356, 29393, 9, 0, 0, 0), (371, 29431, 7, 0, 0, 0),
        (384, 29675, 7, 0, 0, 0), (397, 29864, 7, 0, 0, 0), (410, 29935, 7, 0, 0, 0),
        (424, 30749, 10, 0, 0, 0), (441, 63307, 263, 29, 0, 13), (452, 66097, 1, 0, 0, 0),
        (469, 69608, 7, 0, 0, 0), (477, 78355, 263, 29, 0, 13), (496, 84852, 263, 29, 0, 13),
    )),
    ("Downloaded %d apps via HTTP, %d KB (%d KB compressed)", (
        (10, 4, 1, 15, 3), (16, 8, 85, 539, 140), (34, 11, 26, 265, 64), (49, 402, 1, 2, 0),
        (152, 24268, 4, 28, 8), (169, 26287, 3, 25, 7), (251, 28464, 1, 10, 2), (358, 29394, 2, 10, 3),
        (426, 30750, 2, 10, 3), (443, 63308, 5, 34, 10), (479, 78356, 1, 6, 2), (498, 84853, 3, 13, 4),
    )),
    ("Requesting %d apps, %d packages (full data, %d prev attempts, expected %d KB)", (
        (11, 4, 0, 29, 1024, 16), (17, 8, 153, 0, 1024, 151), (35, 11, 1, 0, 0, 0), (58, 1333, 1, 0, 0, 0),
    )),
    ("UpdatesJob: finished OK, apps updated %d (%d KB), packages updated %d (%d KB)", (
        (12, 4, 1, 15, 29, 15), (18, 9, 238, 731, 0, 0), (30, 9, 0, 0, 0, 0), (36, 12, 27, 265, 0, 0),
        (40, 13, 0, 0, 0, 0), (46, 399, 0, 0, 0, 0), (50, 402, 1, 2, 0, 0), (54, 830, 0, 0, 0, 0),
        (59, 1334, 1, 0, 0, 0), (63, 1335, 0, 0, 0, 0), (77, 1446, 0, 0, 0, 0), (90, 1680, 0, 0, 0, 0),
        (103, 1836, 0, 0, 0, 0), (116, 1935, 0, 0, 0, 0), (129, 2135, 0, 0, 0, 0), (135, 6297, 0, 0, 0, 0),
        (153, 24268, 4, 28, 0, 0), (170, 26287, 3, 25, 0, 0), (184, 26790, 0, 0, 0, 0),
        (197, 27175, 0, 0, 0, 0), (210, 27323, 0, 0, 0, 0), (223, 27442, 0, 0, 0, 0),
        (237, 27695, 0, 0, 0, 0), (252, 28464, 1, 10, 0, 0), (266, 28557, 0, 0, 0, 0),
        (279, 28761, 0, 0, 0, 0), (292, 28827, 0, 0, 0, 0), (305, 28923, 0, 0, 0, 0),
        (318, 28987, 0, 0, 0, 0), (331, 29043, 0, 0, 0, 0), (344, 29091, 0, 0, 0, 0),
        (359, 29394, 2, 10, 0, 0), (373, 29433, 0, 0, 0, 0), (386, 29676, 0, 0, 0, 0),
        (399, 29864, 0, 0, 0, 0), (412, 29935, 0, 0, 0, 0), (427, 30750, 2, 10, 0, 0),
        (444, 63308, 5, 34, 0, 0), (453, 66097, 0, 0, 0, 0), (471, 69609, 0, 0, 0, 0),
        (480, 78356, 1, 6, 0, 0), (499, 84853, 3, 13, 0, 0),
    )),
    ("Requested %d app access tokens, %d received, %d denied", (
        (14, 5, 49, 48, 1), (29, 9, 1, 0, 1), (33, 10, 4, 0, 4), (39, 13, 1, 0, 1), (44, 398, 1, 1, 0),
        (48, 402, 1, 0, 1), (57, 1333, 1, 0, 1), (62, 1335, 1, 0, 1), (76, 1446, 7, 0, 7),
        (89, 1680, 7, 0, 7), (102, 1836, 7, 0, 7), (115, 1935, 7, 0, 7), (128, 2135, 7, 0, 7),
        (134, 6297, 7, 0, 7), (151, 24267, 7, 0, 7), (168, 26286, 7, 0, 7), (183, 26790, 7, 0, 7),
        (196, 27175, 7, 0, 7), (209, 27323, 7, 0, 7), (222, 27442, 7, 0, 7), (236, 27695, 7, 0, 7),
        (250, 28463, 7, 0, 7), (265, 28557, 7, 0, 7), (278, 28761, 7, 0, 7), (291, 28827, 7, 0, 7),
        (304, 28923, 7, 0, 7), (317, 28987, 7, 0, 7), (330, 29043, 7, 0, 7), (343, 29091, 7, 0, 7),
        (357, 29394, 7, 0, 7), (372, 29433, 7, 0, 7), (385, 29676, 7, 0, 7), (398, 29864, 7, 0, 7),
        (411, 29935, 7, 0, 7), (425, 30750, 7, 0, 7), (442, 63308, 7, 0, 7), (470, 69609, 7, 0, 7),
        (478, 78356, 7, 0, 7), (497, 84853, 7, 0, 7),
    )),
    ("Updated SHAs with %d new access tokens", (
        (15, 6, 48), (45, 399, 1),
    )),
    ("UpdatesJob: apps still needs updates, run again", (
        (19, 9), (31, 9), (37, 12), (60, 1334),
    )),
    ("GetValidPlatforms: skipping platform entry  macos for app 1234", (
        (21, 9), (22, 9), (23, 9), (24, 9), (25, 9), (26, 9), (27, 9), (28, 9), (71, 1445), (72, 1445),
        (73, 1445), (84, 1679), (85, 1679), (86, 1679), (97, 1835), (98, 1835), (99, 1835), (110, 1934),
        (111, 1934), (112, 1934), (123, 2134), (124, 2134), (125, 2134), (144, 24266), (145, 24266),
        (146, 24266), (161, 26285), (162, 26285), (163, 26285), (178, 26789), (179, 26789), (180, 26789),
        (191, 27174), (192, 27174), (193, 27174), (204, 27322), (205, 27322), (206, 27322), (217, 27440),
        (218, 27440), (219, 27440), (230, 27694), (231, 27694), (232, 27694), (244, 28462), (245, 28462),
        (246, 28462), (260, 28556), (261, 28556), (262, 28556), (273, 28760), (274, 28760), (275, 28760),
        (286, 28827), (287, 28827), (288, 28827), (299, 28922), (300, 28922), (301, 28922), (312, 28986),
        (313, 28986), (314, 28986), (325, 29042), (326, 29042), (327, 29042), (338, 29090), (339, 29090),
        (340, 29090), (351, 29393), (352, 29393), (353, 29393), (367, 29431), (368, 29431), (369, 29431),
        (380, 29675), (381, 29675), (382, 29675), (393, 29863), (394, 29863), (395, 29863), (406, 29934),
        (407, 29934), (408, 29934), (419, 30748), (420, 30748), (421, 30748), (435, 63307), (436, 63307),
        (437, 63307), (446, 63434), (463, 69608), (464, 69608), (465, 69608), (466, 69608), (467, 69608),
        (488, 84852), (489, 84852), (490, 84852), (491, 84852), (492, 84852),
    )),
    ("App cache succeeded writing %d shards (%d apps) in %d ms", (
        (41, 17, 158, 261, 12), (51, 407, 1, 2, 1), (64, 1339, 1, 4, 2), (154, 24273, 4, 7, 2),
        (171, 26292, 3, 6, 1), (253, 28469, 1, 2, 0), (360, 29399, 2, 4, 0), (428, 30755, 3, 5, 1),
        (445, 63313, 7, 11, 1), (481, 78360, 17, 37, 9), (500, 84858, 3, 6, 2),
    )),
    ("RequestAppInfoUpdate: AppIDs %d", (
        (42, 397, 1001), (52, 829, 1002),
    )),
    ("ThreadedReadShards: read 256 shards, 263 apps", (
        (69, 1370), (82, 1677), (95, 1830), (108, 1932), (121, 2130), (142, 24264), (159, 26284),
        (176, 26788), (189, 27172), (202, 27321), (215, 27439), (228, 27693), (242, 28461), (258, 28554),
        (271, 28759), (284, 28825), (297, 28921), (310, 28984), (323, 29040), (336, 29088), (349, 29390),
        (365, 29429), (378, 29608), (391, 29862), (404, 29933), (417, 30747), (433, 63305), (461, 69606),
        (486, 84850),
    )),
    ("Apps changed: 1=2,3=4,5=6,", (
        (165, 26285), (422, 30749),
    )),
    ("Apps changed: 1=2,", (
        (233, 27695), (247, 28463), (450, 66097),
    )),
    ("Apps changed: 1=2,3=4,", (
        (354, 29393),
    )),
)


def history(start):
    lines = ["\r\n"] * 500
    for template, rows in EVENTS:
        for line, seconds, *fields in rows:
            assert lines[line - 1] == "\r\n"
            lines[line - 1] = fixtures.log_line(start + seconds, template % tuple(fields))
    return "".join(lines).encode("ascii")


def binary_shard(slot, size, ids):
    """Fit even 195-byte files, padding one unused string to the listed size."""
    keys = b"appinfo\0appid\0pad\0a\0b\0c\0d\0"  # pack_shard uses seven keys

    def record(appid, extra):
        return (b"\0" + fixtures.words(0) + b"\2" + fixtures.words(1, appid)
                + b"\1" + fixtures.words(2) + b"x" * extra + b"\0\10\10")

    # 44-byte V42 header, 80-byte index entry and 20-byte digest per app.
    spare = size - 44 - len(keys) - len(ids) * (100 + len(record(1, 0)))
    assert spare >= 0
    index = payload = b""
    for i, appid in enumerate(ids):
        data = record(appid, 0 if i else spare)
        index += fixtures.words(appid, len(payload), len(data) + 20, 64) + bytes(64)
        payload += hashlib.sha1(data).digest() + data
    return fixtures.pack_shard(slot, len(ids), index, keys, payload)


class Replay(fixtures.SplitChecks):
    @staticmethod
    def fixture(root):
        return fixtures.fresh_cache(root, records=())

    def setUp(self):
        super().setUp()
        # Relative offsets preserve the two calendar days without real dates.
        self.start = int(time.mktime((2020, 1, 20, 15, 50, 15, 0, 0, -1)))
        # Date the disposable directory to match the historical session it models.
        os.utime(self.folder, (self.start, self.start))
        if not hasattr(self.folder.stat(), "st_birthtime"):
            # Model only the APFS creation timestamp on other filesystems.
            birth = mock.patch.object(self.sp, "cache_birthtime", return_value=self.start)
            birth.start()
            self.addCleanup(birth.stop)
        self.ids = {slot: [] for slot in range(256)}
        for ident in range(8_000_000, 8_020_000):
            self.ids[self.sp.appinfo_slot(ident)].append(ident)

    def put(self, slot, size, count, stamp):
        path = self.folder / ("appinfo_%02x.vdf" % slot)
        path.write_bytes(binary_shard(slot, size, self.ids[slot][:count]))
        os.utime(path, (stamp, stamp))
        return path

    def snapshot(self, through=500):
        # Prior to the first restart, model two new apps by growing one file
        # each time. At those checkpoints the other files retain their first stamp.
        assert through in (41, 42, 51, 64, 70, 500)
        seconds = {line: offset for _, rows in EVENTS for line, offset, *_ in rows}
        for line, group in FILES.items():
            stamp = self.start + seconds[line if line <= through else 41]
            for slot, size, count in group:
                if line in (51, 64) and line > through:
                    count -= 1
                self.put(slot, size, count, stamp)
        last = self.start + seconds[max(line for line in FILES if line <= through)]
        os.utime(self.folder, (last, last))
        self.log.write_bytes(b"".join(history(self.start).splitlines(keepends=True)[:through]))

    def test_102_request_alone_changes_nothing_but_rewrites_need_a_read(self):
        for n in (41, 42):
            self.snapshot(n)
            self.sp.main(["setup", "--check"])
            self.assertEqual(len(self.sp.app_cache()), 261)
        request = self.log.read_bytes()
        for bad in (b"0", b"1001 failed", b""):
            self.log.write_bytes(request.replace(b"AppIDs 1001", b"AppIDs " + bad))
            self.blocked()
        for n in (51, 64):
            self.snapshot(n)
            self.blocked()
        self.snapshot(70)
        self.sp.main(["setup", "--check"])
        self.assertEqual(len(self.sp.app_cache()), 263)

    def test_103_replay_all_restarts_and_last_write(self):
        self.snapshot()
        files = list(self.folder.iterdir())
        self.assertEqual(len(files), 158)
        self.assertEqual(sum(p.stat().st_size for p in files), 667_774)
        raw = self.log.read_bytes()
        self.assertEqual(len(raw.splitlines()), 500)
        self.assertEqual(raw.count(b"Client version:"), 30)
        self.assertEqual(raw.count(b"ThreadedReadShards: read 256 shards, 263 apps"), 29)
        self.assertEqual(raw.count(b"App cache succeeded writing"), 11)
        self.assertEqual(raw.count(b"RequestAppInfoUpdate:"), 2)
        expected = {app for group in FILES.values() for slot, _, count in group for app in self.ids[slot][:count]}
        self.assertEqual(len(expected), 263)
        config = self.config.read_bytes()
        self.sp.main(["setup", "--check"])
        self.assertEqual(set(self.sp.app_cache()), expected)
        with mock.patch("builtins.print"):
            self.sp.main(["setup", "--dry-run"])
        self.assertEqual(self.config.read_bytes(), config)
        self.assertEqual(self.log.read_bytes(), raw)
        self.assertFalse(Path(self.sp.TOOLS_DIR).exists())

        (self.root / "Steam.AppBundle/Steam/Contents/MacOS").mkdir(parents=True)
        Path(self.sp.TOOLS_DIR).mkdir()
        with mock.patch("builtins.print"):
            self.sp.main(["setup"])
            self.assertTrue(self.sp.tools_installed())
            configured = self.config.read_bytes()
            self.sp.main(["setup"])
        self.assertTrue(self.sp.tools_installed())
        self.assertEqual(self.config.read_bytes(), configured)
        self.assertEqual(self.log.read_bytes(), raw)

    def test_103_lost_or_changed_files_and_absent_games(self):
        self.snapshot()
        self.sp.main(["setup", "--check"])
        manifest = self.root / "steamapps/appmanifest_999.acf"
        manifest.write_text('"AppState" {}')
        self.blocked()
        manifest.unlink()
        original = self.folder.stat().st_mtime
        path = self.folder / "appinfo_00.vdf"
        data = path.read_bytes()
        stamp = path.stat().st_mtime
        path.unlink()
        os.utime(self.folder, (original, original))
        self.blocked()
        for bad in (data[:-1], binary_shard(0, len(data), self.ids[0][:2])):
            # Even a well-formed extra record needs evidence after the last 263-app read.
            path.write_bytes(bad)
            os.utime(path, (stamp, stamp))
            os.utime(self.folder, (original, original))
            self.blocked()
        self.put(0, len(data), 1, stamp)
        self.sp.main(["setup", "--check"])
        # Same overall count, but five records at the final write instead of six.
        self.put(0, len(data), 2, stamp)
        self.put(5, 2901, 1, original)
        self.blocked()

    def test_103_inconsistent_history_does_not_authorise_setup(self):
        self.snapshot()
        lines = self.log.read_bytes().splitlines(keepends=True)
        self.sp.main(["setup", "--check"])
        for n, old, new in (
            (42, b"AppIDs 1001", b"AppIDs invalid"),
            (51, b"succeeded", b"failed"),
            (69, b"263 apps", b"264 apps"),
            (82, b"256 shards", b"158 shards"),
            (486, b"263 apps", b"262 apps"),
            (494, b"force all", b"partial"),
            (495, b"Change number 1->2, apps: 0/0, packages: 0/0", b"Apps changed: 1=2,"),
            (496, b"263 apps", b"262 apps"),
            (497, b"Requested 7 app access tokens, 0 received, 7 denied", b"Apps changed: force all"),
            (499, b"finished OK", b"failed"),
            (500, b"(6 apps)", b"(5 apps)"),
        ):
            with self.subTest(line=n):
                changed = lines.copy()
                self.assertIn(old, changed[n - 1])
                changed[n - 1] = changed[n - 1].replace(old, new)
                self.log.write_bytes(b"".join(changed))
                self.blocked()
        raw = b"".join(lines)
        pending = fixtures.log_line(self.start + 85000,
                                    "Requesting 1 apps, 0 packages (meta data, 0 prev attempts, expected 1 KB)")
        for bad in (raw[:-1], b"".join(lines[66:]), raw + lines[40], raw.replace(lines[81], b""),
                    raw.replace(lines[499], b""), raw.replace(lines[498], b""), raw + pending.encode()):
            self.log.write_bytes(bad)
            self.blocked()

    def test_102_smaller_rewrite_needs_corroboration(self):
        # A different client and slot set. One slot grew from one record to two.
        for slot, count in ((3, 2), (31, 2), (42, 1), (115, 1)):
            self.put(slot, 900, count, self.start + (12 if slot == 3 else 5))
        os.utime(self.folder, (self.start + 12, self.start + 12))
        transcript = (
            (0, "Client version: 12345"),
            (0, "CAppInfoCacheReadFromDiskThread took 0 milliseconds to initialize"),
            (5, "App cache succeeded writing 4 shards (5 apps) in 5 ms"),
            (6, "RequestAppInfoUpdate: AppIDs 501"),
            (7, "Requesting 1 apps, 0 packages (meta data, 0 prev attempts, expected 3 KB)"),
            (8, "UpdatesJob: finished OK, apps updated 1 (1 KB), packages updated 0 (0 KB)"),
            (12, "App cache succeeded writing 1 shards (2 apps) in 1 ms"),
            (30, "Client version: 12345"),
            (30, "ThreadedReadShards: read 256 shards, 6 apps"),
            (30, "CAppInfoCacheReadFromDiskThread took 2 milliseconds to initialize"),
        )
        lines = [fixtures.log_line(self.start + t, msg).encode() for t, msg in transcript]
        data = b"".join(lines)
        self.log.write_bytes(data)
        self.sp.main(["setup", "--check"])
        self.assertEqual(len(self.sp.app_cache()), 6)
        for bad in (b"".join(lines[:7]), b"".join(lines[:9]), data.replace(lines[5], b""),
                    data.replace(b"read 256 shards", b"read 4 shards"),
                    data.replace(b"read 256 shards, 6 apps", b"read 256 shards, 5 apps")):
            self.log.write_bytes(bad)
            self.blocked()
