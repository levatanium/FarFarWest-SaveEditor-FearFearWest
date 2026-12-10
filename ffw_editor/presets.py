"""
Preset transformations for FarFarWest saves.

Each preset operates on the parsed `playerProgress` struct (a list of
properties as produced by GvasFile.parse). Most presets modify existing
records in place; the fish preset can add known entries by cloning
metadata from a game-created inventory record.
"""
from __future__ import annotations

import copy
from dataclasses import dataclass
from typing import Any, Callable
from .i18n import I18N

INT32_MAX = 2147483647


def _short(name: str) -> str:
    return name.split("_", 1)[0]


def _find(props: list[dict], prefix: str) -> dict | None:
    return next((p for p in props if p["_name"].startswith(prefix)), None)


def _inventory_entries(props: list[dict]):
    inv = _find(props, "runtimeInventory")
    if not inv:
        return
    for entry in inv["value"]:
        name_p = next((p for p in entry if _short(p["_name"]) == "name"), None)
        amt_p = next((p for p in entry if _short(p["_name"]) == "amount"), None)
        if name_p and amt_p:
            yield str(name_p["value"]), amt_p


def _challenges(props: list[dict]):
    ch = _find(props, "challenges")
    return ch["value"]["items"] if ch else []


def _find_inventory_amount(props, item_name: str):
    aliases = {
        "itemIce": ("itemIce", "itemFrost"),
        "itemFrost": ("itemFrost", "itemIce"),
        "itemCactus": ("itemCactus",),
    }.get(item_name, (item_name,))
    for name, amount in _inventory_entries(props):
        if name in aliases:
            return amount
    return None


# --- preset implementations ----------------------------------------------

def preset_max_money(props):
    n = 0
    for name, amt in _inventory_entries(props):
        if name.startswith("money") or "candle" in name.lower():
            amt["value"] = 999_999
            n += 1
    return I18N.t("msg_currency_stacks", n=n)


def preset_max_item_levels(props):
    n = 0
    for item in _challenges(props):
        key = str(item["key"])
        if key.startswith("item") and key.endswith("Lvl"):
            item["value"] = 100
            n += 1
            # Synchronize only a game-created XP record. Never add entries.
            amount = _find_inventory_amount(props, key[:-3])
            if amount is not None:
                amount["value"] = 100_000
    return I18N.t("msg_item_levels", n=n)


def preset_unlock_difficulties(props):
    p = _find(props, "unlockedDifficulties")
    if p:
        p["value"] = 4
        return I18N.t("msg_unlocked_diff")
    return I18N.t("err_diff_not_found")


def _set_owned_by_prefix(props, prefix: str, label_key: str):
    n = 0
    for name, amt in _inventory_entries(props):
        if name.startswith(prefix):
            if amt["value"] < 1:
                amt["value"] = 1
            n += 1
    return I18N.t("msg_owned_label", n=n, label=I18N.t(label_key))


def preset_unlock_skins(props):     return _set_owned_by_prefix(props, "skin",  "label_skins")
def preset_unlock_mounts(props):    return _set_owned_by_prefix(props, "mount", "label_mounts")
def preset_unlock_emotes(props):    return _set_owned_by_prefix(props, "emote", "label_emotes")
def preset_unlock_titles(props):    return _set_owned_by_prefix(props, "title", "label_titles")
def preset_unlock_maps(props):      return _set_owned_by_prefix(props, "map",   "label_maps")


def preset_unlock_jokers(props):
    n = 0
    for name, amt in _inventory_entries(props):
        if name.startswith("joker") and amt["value"] < 1:
            amt["value"] = 1
            n += 1
    return I18N.t("msg_unlocked_jokers", n=n)


def preset_stack_items(props):
    """Stack consumable / weapon items to 99,999. Skips fragments,
    prestige unlocks, upgrade slot counters, and the special weapons."""
    skip_suffixes = ("Fragment", "Prestige")
    n = 0
    for name, amt in _inventory_entries(props):
        if not name.startswith("item"):
            continue
        if any(name.endswith(s) for s in skip_suffixes):
            continue
        if name.startswith("upgradeSlot"):
            continue
        amt["value"] = 99_999
        n += 1
    return I18N.t("msg_stacked_items", n=n)


UNIQUE_FISH = (
    "fishCanCrab_unique",
    "fishHorseshoeCrab_unique",
    "fishLanternMonkfish_unique",
    "fishLarvaFish_unique",
    "fishLavaFish_unique",
    "fishLionfish_unique",
    "fishMammothFish_unique",
    "fishOctupusMushroom_unique",
    "fishRibbonfish_unique",
)

MAIN_FISH = (
    "fishAngelFish",
    "fishGoldFish",
    "fishSwordfish",
    "fishPufferfish",
    "fishShark",
)
FISH_RARITIES = ("classic", "fine", "prime", "mythic", "legendary", "shiny")
REGULAR_FISH = tuple(
    f"{species}_{rarity}" for species in MAIN_FISH for rarity in FISH_RARITIES
)
FISH_NAME_ALIASES = {
    "fishOctopus_unique": "fishOctupusMushroom_unique",
    "fishOctupus_unique": "fishOctupusMushroom_unique",
    "fishOctopusMushroom_unique": "fishOctupusMushroom_unique",
}


def preset_give_fish(props):
    inventory = _find(props, "runtimeInventory")
    if not inventory:
        return I18N.t("err_fish_inventory")

    entries = inventory["value"]
    fish_records = {}
    fish_template = None
    inventory_template = None
    for entry in entries:
        name_p = next((p for p in entry if _short(p["_name"]) == "name"), None)
        amount_p = next((p for p in entry if _short(p["_name"]) == "amount"), None)
        if not name_p or not amount_p:
            continue
        if inventory_template is None:
            inventory_template = entry
        name = str(name_p["value"])
        if name.startswith("fish"):
            if fish_template is None:
                fish_template = entry
            fish_records[name] = (name_p, amount_p, entry)

    for alias, canonical in FISH_NAME_ALIASES.items():
        alias_record = fish_records.pop(alias, None)
        if alias_record is None:
            continue
        if canonical in fish_records:
            entries.remove(alias_record[2])
        else:
            alias_record[0]["value"] = canonical
            fish_records[canonical] = alias_record

    template = fish_template or inventory_template
    if template is None:
        return I18N.t("err_fish_inventory")

    for name, (_name_p, amount_p, _entry) in fish_records.items():
        amount_p["value"] = 5

    def ensure_fish(name: str, amount: int):
        record = fish_records.get(name)
        if record is not None:
            record[1]["value"] = amount
        else:
            entry = copy.deepcopy(template)
            name_p = next(p for p in entry if _short(p["_name"]) == "name")
            amount_p = next(p for p in entry if _short(p["_name"]) == "amount")
            name_p["value"] = name
            amount_p["value"] = amount
            entries.append(entry)
            fish_records[name] = (name_p, amount_p, entry)

    for name in REGULAR_FISH:
        ensure_fish(name, 5)
    for name in UNIQUE_FISH:
        ensure_fish(name, 5)

    return I18N.t("msg_fish_stacks", regular=len(REGULAR_FISH), unique=len(UNIQUE_FISH))


# Per-item maximum ranks confirmed by the supplied save. Unknown tweaks keep
# their current value rather than being raised to an unverified rank.
UPGRADE_CAPS = {
    "itemHero": {
        "jokerUpgradeSpellCooldownReduction": 6, "jokerUpgradeHeroSpeed": 6,
        "jokerUpgradeHeal": 6, "jokerUpgradeTotalAmmoBag": 16,
        "jokerUpgradeJumpHeight": 6, "jokerUpgradeLuck": 5,
    },
    "itemBoomerang": {
        "jokerUpgradeDamage": 8, "jokerUpgradeLifesteal": 5,
        "jokerUpgradeDrawSpeed": 3, "jokerUpgradeBoomerangLingeringTime": 8,
        "jokerUpgradeBoomerangRange": 8,
    },
    "itemDualRevolver": {
        "jokerUpgradeDamage": 8, "jokerUpgradeReloadSpeed": 16,
        "jokerUpgradeTotalAmmoBagC": 16, "jokerUpgradeFirerate": 16,
        "jokerUpgradeLifesteal": 5, "jokerUpgradeAccuracy": 5,
        "jokerUpgradeDrawSpeed": 3,
    },
    "itemLongRanger": {
        "jokerUpgradeDamage": 8, "jokerUpgradeClipSize": 16,
        "jokerUpgradeReloadSpeed": 16, "jokerUpgradeDrawSpeed": 3,
        "jokerUpgradeFirerate": 16,
    },
    "itemPistol": {
        "jokerUpgradeDamage": 8, "jokerUpgradeFirerate": 16,
        "jokerUpgradeClipSize": 16, "jokerUpgradeReloadSpeed": 16,
        "jokerUpgradeLifesteal": 5, "jokerUpgradeDrawSpeed": 3,
    },
    "itemBow": {
        "jokerUpgradeDamage": 8, "jokerUpgradeFirerateC": 8,
        "jokerUpgradeTotalAmmoBagC": 16, "jokerUpgradeLifesteal": 5,
        "jokerUpgradeDrawSpeed": 3,
    },
    "itemSheriffStar": {
        "jokerUpgradeDamage": 8, "jokerUpgradeFirerate": 16,
        "jokerUpgradeLifesteal": 5, "jokerUpgradeDrawSpeed": 3,
        "jokerUpgradeSherrifStarPickUpRange": 10,
    },
    "itemBanjo": {
        "jokerUpgradeDamage": 8, "jokerUpgradeFirerateB": 8,
        "jokerUpgradeWeaponMeleeRange": 10, "jokerUpgradeDrawSpeed": 3,
        "jokerUpgradeChordCapacity": 5,
    },
    "itemQuadCylinder": {
        "jokerUpgradeDamage": 8, "jokerUpgradeFirerate": 16,
        "jokerUpgradeClipSize": 16, "jokerUpgradeReloadSpeed": 16,
        "jokerUpgradeAccuracy": 5, "jokerUpgradeDrawSpeed": 3,
    },
    "itemMinigun": {
        "jokerUpgradeDamage": 8, "jokerUpgradeFirerateB": 8,
        "jokerUpgradeTotalAmmoBagC": 16, "jokerUpgradeAccuracy": 5,
        "jokerUpgradeDrawSpeed": 3,
    },
    "itemShotgun": {
        "jokerUpgradeDamage": 8, "jokerUpgradeFirerate": 16,
        "jokerUpgradeClipSize": 16, "jokerUpgradeReloadSpeed": 16,
        "jokerUpgradeAccuracy": 5, "jokerUpgradeDrawSpeed": 3,
    },
    "itemWinchester": {
        "jokerUpgradeDamage": 8, "jokerUpgradeFirerate": 16,
        "jokerUpgradeClipSize": 16, "jokerUpgradeReloadSpeed": 16,
        "jokerUpgradeDrawSpeed": 3,
    },
    "itemKnuckles": {
        "jokerUpgradeDamage": 8, "jokerUpgradeFirerateB": 8,
        "jokerUpgradeWeaponMeleeRange": 10, "jokerUpgradeDrawSpeed": 3,
        "jokerUpgradeChargingSpeed": 4,
    },
    "itemLasso": {
        "jokerUpgradeDamage": 8, "jokerUpgradeFirerateB": 8,
        "jokerUpgradeWeaponMeleeRange": 10, "jokerUpgradeDrawSpeed": 3,
        "jokerUpgradeChargingSpeed": 4,
    },
    "itemJetpack": {
        "jokerUpgradeDrawSpeed": 3, "jokerUpgradeJetpackFlightDuration": 10,
        "jokerUpgradeJetpackForce": 10, "jokerUpgradeJetpackFuel": 12,
        "jokerUpgradeDamage": 8,
    },
}


def preset_max_upgrades(props):
    ups = _find(props, "itemsUpgrades")
    if not ups:
        return "itemsUpgrades not found"
    items = ups["value"]["items"]
    item_records = {str(item["key"]): item for item in items}
    item_template = next(iter(items), None)
    if item_template is None:
        return "itemsUpgrades has no weapon records"

    for item_name in UPGRADE_CAPS:
        if item_name not in item_records:
            item = copy.deepcopy(item_template)
            item["key"] = item_name
            tweaks_p = next(
                (p for p in item["value"] if _short(p["_name"]) == "tweaks"),
                None,
            )
            if tweaks_p:
                tweaks_p["value"]["items"] = []
            items.append(item)
            item_records[item_name] = item

    inventory_prop = _find(props, "runtimeInventory")
    inventory_entries = inventory_prop["value"] if inventory_prop else []
    inventory_records = {}
    inventory_template = next(iter(inventory_entries), None)
    for entry in inventory_entries:
        name_p = next((p for p in entry if _short(p["_name"]) == "name"), None)
        amount_p = next((p for p in entry if _short(p["_name"]) == "amount"), None)
        if name_p and amount_p:
            inventory_records[str(name_p["value"])] = (amount_p, entry)

    n = 0
    for item_name, item in item_records.items():
        item_name = str(item["key"])
        tweaks_p = next((p for p in item["value"] if _short(p["_name"]) == "tweaks"), None)
        if not tweaks_p:
            continue
        tweak_items = tweaks_p["value"]["items"]
        tweak_records = {str(tweak["key"]): tweak for tweak in tweak_items}
        for key, cap in UPGRADE_CAPS.get(item_name, {}).items():
            tweak = tweak_records.get(key)
            if tweak is None:
                tweak = {"key": key, "value": cap}
                tweak_items.append(tweak)
                tweak_records[key] = tweak
            tweak["value"] = cap
            n += 1

        if item_name not in UPGRADE_CAPS:
            continue
        allocated = sum(int(tweak.get("value", 0)) for tweak in tweak_items)
        if inventory_template is not None:
            slot_name = f"upgradeSlot{item_name}"
            purchased = inventory_records.get(f"purchasedUpgradeSlot{item_name}")
            purchased_count = int(purchased[0]["value"]) if purchased else 0
            slot_amount = inventory_records.get(slot_name)
            if slot_amount is None:
                entry = copy.deepcopy(inventory_template)
                name_p = next(p for p in entry if _short(p["_name"]) == "name")
                amount_p = next(p for p in entry if _short(p["_name"]) == "amount")
                name_p["value"] = slot_name
                amount_p["value"] = max(0, allocated - purchased_count)
                inventory_entries.append(entry)
                inventory_records[slot_name] = (amount_p, entry)
            else:
                slot_amount[0]["value"] = max(0, allocated - purchased_count)
    return I18N.t("msg_maxed_upgrades", n=n)


def preset_complete_challenges(props):
    rewarded_p = _find(props, "rewardedChallenges")
    challenges_p = _find(props, "challenges")
    if not rewarded_p or not challenges_p:
        return I18N.t("err_challenges_not_found")
    have = set(rewarded_p["value"])
    added = 0
    for item in challenges_p["value"]["items"]:
        key = str(item["key"])
        # Only synth-able challenges we know exist as rewards follow the
        # naming convention used in rewardedChallenges. Stat counters
        # (killEnemy, etc) aren't rewards. Filter to those starting with
        # "challenge".
        # However the game's rewarded list uses names like
        # "challengeWinNormal" rather than the raw counter "Normal". So
        # we only push entries already shaped like challenge IDs.
        if key.startswith("challenge") and key not in have:
            rewarded_p["value"].append(key)
            have.add(key)
            added += 1
    return I18N.t("msg_challenges_rewarded", added=added, total=len(have))


def preset_equip_legend_title(props):
    title_p = _find(props, "title")
    if title_p:
        title_p["value"] = "titleLegendOfTheFarFarWest"
        return I18N.t("msg_equipped_legend")
    return I18N.t("err_title_not_found")


# --- registry ------------------------------------------------------------

@dataclass
class Preset:
    key: str
    name: str
    description: str
    apply: Callable[[list[dict]], str]


PRESETS: list[Preset] = [
    Preset("money",        "preset_money_name",
           "preset_money_desc",
           preset_max_money),
    Preset("levels",       "preset_levels_name",
           "preset_levels_desc",
           preset_max_item_levels),
    Preset("upgrades",     "preset_upgrades_name",
           "preset_upgrades_desc",
           preset_max_upgrades),
    Preset("difficulties", "preset_difficulties_name",
           "preset_difficulties_desc",
           preset_unlock_difficulties),
    Preset("skins",        "preset_skins_name",
           "preset_skins_desc",
           preset_unlock_skins),
    Preset("mounts",       "preset_mounts_name",
           "preset_mounts_desc",
           preset_unlock_mounts),
    Preset("emotes",       "preset_emotes_name",
           "preset_emotes_desc",
           preset_unlock_emotes),
    Preset("titles",       "preset_titles_name",
           "preset_titles_desc",
           preset_unlock_titles),
    Preset("maps",         "preset_maps_name",
           "preset_maps_desc",
           preset_unlock_maps),
    Preset("jokers",       "preset_jokers_name",
           "preset_jokers_desc",
           preset_unlock_jokers),
    Preset("items",        "preset_items_name",
           "preset_items_desc",
           preset_stack_items),
    Preset("fish",         "preset_fish_name",
           "preset_fish_desc",
           preset_give_fish),
    Preset("challenges",   "preset_challenges_name",
           "preset_challenges_desc",
           preset_complete_challenges),
    Preset("legend",       "preset_legend_name",
           "preset_legend_desc",
           preset_equip_legend_title),
]


def apply_presets(props: list[dict], keys: list[str]) -> list[str]:
    by_key = {p.key: p for p in PRESETS}
    log = []
    for k in keys:
        preset = by_key.get(k)
        if not preset:
            continue
        try:
            log.append(f"[{I18N.t(preset.name)}] {preset.apply(props)}")
        except Exception as exc:
            log.append(f"[{I18N.t(preset.name)}] FAILED: {exc}")
    return log
