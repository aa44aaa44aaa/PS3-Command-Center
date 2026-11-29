"""Realistic mock dataset for `--demo` UI preview mode and automated screenshot generation."""

from __future__ import annotations

from ps3_center.models import InstalledGame, RemotePkgItem, TelemetryData


def get_demo_telemetry() -> TelemetryData:
    return TelemetryData(
        online=True,
        cpu_c=58,
        rsx_c=61,
        fan_pct=38,
        hdd_free_gb=142.6,
        hdd_total_gb=465.0,
        mem_free_kb=21480,
        games_count=14,
        pkgs_remote_count=5,
        pkgs_remote_gb=16.84,
        firmware="4.91.2 Evilnat PEX",
        webman_ver="1.47.46",
        uptime="02:41:18",
        total_on_time="184d 11:22:09",
        syscalls_state="Activas",
        current_game="BCUS98111 • God of War III",
    )


def get_demo_temp_history() -> tuple[list[int], list[int]]:
    cpu = [51, 52, 53, 54, 55, 56, 57, 56, 58, 59, 60, 58, 57, 58, 59, 60, 59, 58, 57, 58, 59, 58]
    rsx = [54, 55, 56, 57, 58, 59, 60, 59, 61, 62, 63, 61, 60, 61, 62, 63, 62, 61, 60, 61, 62, 61]
    return cpu, rsx


def get_demo_queue() -> tuple[list[str], dict[str, dict]]:
    order = [
        "https://www.mediafire.com/file/demo01/The_Last_of_Us_BCUS98174_Part1.pkg/file",
        "https://www.mediafire.com/file/demo02/Gran_Turismo_6_BCUS98296_Update_1.22.pkg/file",
        "local://C:/PS3_Games/Red_Dead_Redemption_GOTY.iso",
        "https://www.mediafire.com/file/demo04/Metal_Gear_Solid_4_BLUS30109_DLC.pkg/file",
        "https://www.mediafire.com/file/demo05/Shadow_of_the_Colossus_HD_NPUB30680.pkg/file",
    ]
    items = {
        order[0]: {
            "filename": "The_Last_of_Us_BCUS98174_Part1.pkg",
            "stage": "subiendo_ftp",
            "total_bytes": 4_294_967_296,
            "downloaded_bytes": 4_294_967_296,
            "ftp_uploaded_bytes": 2_920_577_761,
        },
        order[1]: {
            "filename": "Gran_Turismo_6_BCUS98296_Update_1.22.pkg",
            "stage": "descargado",
            "total_bytes": 1_845_493_760,
            "downloaded_bytes": 1_845_493_760,
            "ftp_uploaded_bytes": 0,
        },
        order[2]: {
            "filename": "Red_Dead_Redemption_GOTY.iso",
            "stage": "pendiente",
            "total_bytes": 8_375_186_227,
            "downloaded_bytes": 8_375_186_227,
            "ftp_uploaded_bytes": 0,
            "is_local_file": True,
            "local_path": "C:/PS3_Games/Red_Dead_Redemption_GOTY.iso",
        },
        order[3]: {
            "filename": "Metal_Gear_Solid_4_BLUS30109_DLC.pkg",
            "stage": "pendiente",
            "total_bytes": 624_951_296,
            "downloaded_bytes": 0,
            "ftp_uploaded_bytes": 0,
        },
        order[4]: {
            "filename": "Shadow_of_the_Colossus_HD_NPUB30680.pkg",
            "stage": "completado",
            "total_bytes": 6_442_450_944,
            "downloaded_bytes": 6_442_450_944,
            "ftp_uploaded_bytes": 6_442_450_944,
        },
    }
    return order, items


def get_demo_remote_pkgs() -> list[RemotePkgItem]:
    return [
        RemotePkgItem(
            name="God_of_War_Ascension_BCUS98232_Part1.pkg",
            folder="/dev_hdd0/packages",
            full_path="/dev_hdd0/packages/God_of_War_Ascension_BCUS98232_Part1.pkg",
            size_bytes=4_294_967_296,
            selected=True,
        ),
        RemotePkgItem(
            name="Uncharted_3_Drakes_Deception_BCUS98233.pkg",
            folder="/dev_hdd0/packages",
            full_path="/dev_hdd0/packages/Uncharted_3_Drakes_Deception_BCUS98233.pkg",
            size_bytes=4_120_000_000,
            selected=True,
        ),
        RemotePkgItem(
            name="Grand_Theft_Auto_V_BLUS31156_Update_1.27.pkg",
            folder="/dev_hdd0/packages",
            full_path="/dev_hdd0/packages/Grand_Theft_Auto_V_BLUS31156_Update_1.27.pkg",
            size_bytes=2_150_400_000,
        ),
        RemotePkgItem(
            name="Persona_5_NPUB31848_Fix_DLC.pkg",
            folder="/dev_hdd0/PKG",
            full_path="/dev_hdd0/PKG/Persona_5_NPUB31848_Fix_DLC.pkg",
            size_bytes=784_334_848,
        ),
        RemotePkgItem(
            name="webMAN_MOD_1.47.46_Installer.pkg",
            folder="/dev_hdd0/packages",
            full_path="/dev_hdd0/packages/webMAN_MOD_1.47.46_Installer.pkg",
            size_bytes=12_451_840,
        ),
    ]


def get_demo_games() -> list[InstalledGame]:
    return [
        InstalledGame(
            code="BCUS98111",
            title="God of War III",
            version="v1.03",
            category_label="Juego PSN / HDD0 (HG)",
            path="/dev_hdd0/game/BCUS98111",
            mountable=False,
        ),
        InstalledGame(
            code="BCUS98174",
            title="The Last of Us",
            version="v1.11",
            category_label="Juego PSN / HDD0 (HG)",
            path="/dev_hdd0/game/BCUS98174",
            mountable=False,
        ),
        InstalledGame(
            code="NPUB31848",
            title="Persona 5",
            version="v1.00",
            category_label="Juego PSN / HDD0 (HG)",
            path="/dev_hdd0/game/NPUB31848",
            mountable=False,
        ),
        InstalledGame(
            code="PS3ISO",
            title="Red Dead Redemption: Game of the Year Edition",
            version="ISO",
            category_label="PS3 ISO",
            path="/dev_hdd0/PS3ISO/Red_Dead_Redemption_GOTY.iso",
            mountable=True,
        ),
        InstalledGame(
            code="PS3ISO",
            title="Metal Gear Solid 4: Guns of the Patriots",
            version="ISO",
            category_label="PS3 ISO",
            path="/dev_hdd0/PS3ISO/Metal_Gear_Solid_4.iso",
            mountable=True,
        ),
        InstalledGame(
            code="PS2ISO",
            title="Silent Hill 2: Director's Cut",
            version="ISO",
            category_label="PS2 ISO",
            path="/dev_hdd0/PS2ISO/Silent_Hill_2.iso",
            mountable=True,
        ),
        InstalledGame(
            code="NPUB30680",
            title="Shadow of the Colossus HD",
            version="v1.01",
            category_label="Juego PSN / HDD0 (HG)",
            path="/dev_hdd0/game/NPUB30680",
            mountable=False,
        ),
    ]
