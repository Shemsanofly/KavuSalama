"""Bilingual (Kiswahili / English) texts for rule results.

Wording rules for this catalog:
* Never state that grain is "safe", "aflatoxin free" or that spoilage is prevented.
* A met criterion is reported as exactly that - one criterion - plus the remaining checks.
"""

CROP_NAMES = {"MAIZE": {"sw": "mahindi", "en": "maize"}}

MESSAGES: dict[str, dict[str, dict[str, str]]] = {
    "MOISTURE_ABOVE_CRITERION": {
        "title": {
            "sw": "Unyevu wa nafaka uko juu ya kigezo cha kuhifadhi",
            "en": "Grain moisture above storage criterion",
        },
        "explanation": {
            "sw": "Unyevu wa nafaka uliopimwa ni {value}%, juu ya kigezo cha kuhifadhi "
            "kilichowekwa cha {limit}% kwa {crop}.",
            "en": "Measured grain moisture is {value}%, above the configured storage "
            "criterion of {limit}% for {crop}.",
        },
        "action": {
            "sw": "Endelea kukausha nafaka, kisha pima unyevu tena kwa kipimo "
            "kilichorekebishwa kabla ya kuhifadhi.",
            "en": "Continue drying the grain, then remeasure moisture with a calibrated "
            "meter before storage.",
        },
    },
    "MOISTURE_CRITERION_MET": {
        "title": {
            "sw": "Kigezo cha unyevu kimefikiwa",
            "en": "Moisture criterion met",
        },
        "explanation": {
            "sw": "Unyevu wa nafaka uliopimwa ni {value}%, ndani ya kigezo cha kuhifadhi "
            "cha {limit}%. Hiki ni kipimo kimoja tu; hakithibitishi kuwa nafaka ni salama "
            "wala haina sumukuvu (aflatoksini).",
            "en": "Measured grain moisture is {value}%, within the configured storage "
            "criterion of {limit}%. This is one measurement only; it does not confirm "
            "that the grain is safe or free from aflatoxin.",
        },
        "action": {
            "sw": "Thibitisha kwa vipimo zaidi kutoka sehemu kadhaa za mzigo, na kagua "
            "mahitaji mengine ya uhifadhi: ghala safi, kavu na lenye hewa, udhibiti wa "
            "wadudu, na ukaguzi wa ukungu.",
            "en": "Confirm with further measurements from several points in the batch, and "
            "check the other storage requirements: a clean, dry, ventilated store, pest "
            "control, and inspection for mould.",
        },
    },
    "MOISTURE_INVALID": {
        "title": {"sw": "Kipimo cha unyevu si sahihi", "en": "Invalid moisture reading"},
        "explanation": {
            "sw": "Kipimo cha unyevu wa nafaka cha {value}% kiko nje ya kiwango "
            "kinachowezekana ({min}–{max}%) kwa zao hili na kipimo hiki.",
            "en": "The grain moisture reading of {value}% is outside the plausible range "
            "({min}–{max}%) for this crop and meter.",
        },
        "action": {
            "sw": "Pima unyevu wa nafaka tena. Hakikisha kipimo kimerekebishwa na "
            "kimewekwa kwa zao sahihi.",
            "en": "Remeasure the grain moisture. Check that the meter is calibrated and set "
            "to the correct crop.",
        },
    },
    "MOISTURE_UNEVEN": {
        "title": {
            "sw": "Unyevu unatofautiana kati ya sampuli",
            "en": "Grain moisture varies between samples",
        },
        "explanation": {
            "sw": "Sampuli {count} zilipimwa: chini {min}%, juu {max}%, wastani {mean}% "
            "(kigezo {limit}%). Tofauti hii inaonyesha baadhi ya sehemu za mzigo bado zina "
            "unyevu zaidi kuliko nyingine.",
            "en": "{count} samples were measured: lowest {min}%, highest {max}%, average {mean}% "
            "(criterion {limit}%). This difference shows that parts of the batch are still "
            "wetter than others.",
        },
        "action": {
            "sw": "Geuza na changanya nafaka, kausha zaidi sehemu zenye unyevu, kisha pima "
            "sampuli tena kutoka sehemu tofauti za mzigo.",
            "en": "Turn and mix the grain, dry the wetter portions further, then sample again "
            "from different parts of the batch.",
        },
    },
    "HUMIDITY_PROLONGED": {
        "title": {
            "sw": "Unyevu wa hewa uko juu kwa muda mrefu",
            "en": "Prolonged high relative humidity",
        },
        "explanation": {
            "sw": "Unyevu wa hewa kuzunguka nafaka umekuwa juu ya {limit}% kwa takriban "
            "saa {hours} (kipimo cha mwisho {value}%).",
            "en": "Relative humidity around the grain has been above {limit}% for about "
            "{hours} hours (latest reading {value}%).",
        },
        "action": {
            "sw": "Boresha upitishaji wa hewa, weka magunia juu ya chaga mbali na sakafu na "
            "kuta, zuia mvua isiingie ghalani, kisha pima unyevu wa nafaka tena.",
            "en": "Improve ventilation, keep bags on pallets away from the floor and walls, "
            "protect the store from rain, then remeasure grain moisture.",
        },
    },
    "TEMPERATURE_ABOVE_CRITERION": {
        "title": {
            "sw": "Joto la ghala liko juu ya kigezo",
            "en": "Storage temperature above criterion",
        },
        "explanation": {
            "sw": "Joto ni {value}°C, juu ya kigezo kilichowekwa cha {limit}°C.",
            "en": "Temperature is {value}°C, above the configured criterion of {limit}°C.",
        },
        "action": {
            "sw": "Kagua ghala kuona sehemu zenye joto, wadudu au ukungu, na boresha "
            "upitishaji wa hewa.",
            "en": "Inspect the store for hot spots, insects or mould, and improve ventilation.",
        },
    },
    "SENSOR_READING_INVALID": {
        "title": {"sw": "Kipimo cha kihisi si sahihi", "en": "Sensor reading invalid"},
        "explanation": {
            "sw": "Kifaa kimetuma thamani iliyo nje ya kiwango kinachowezekana: {detail}.",
            "en": "The device reported a value outside the plausible range: {detail}.",
        },
        "action": {
            "sw": "Kagua mahali kihisi kilipowekwa na nyaya zake. Wasiliana na msaada "
            "tatizo likiendelea.",
            "en": "Check the sensor placement and wiring. Contact support if the problem "
            "continues.",
        },
    },
    "DATA_STALE": {
        "title": {"sw": "Hakuna vipimo vipya", "en": "Measurement data stale"},
        "explanation": {
            "sw": "Hakuna kipimo kilichopokelewa kwa mzigo huu kwa dakika {minutes} "
            "(kikomo ni dakika {limit}).",
            "en": "No measurement has been received for this batch for {minutes} minutes "
            "(limit {limit} minutes).",
        },
        "action": {
            "sw": "Hakikisha kifaa kina umeme na kimeunganishwa, au weka kipimo kwa mkono.",
            "en": "Check that the device is powered and connected, or record a manual measurement.",
        },
    },
    "DEVICE_OFFLINE": {
        "title": {"sw": "Kifaa hakipo mtandaoni", "en": "Device disconnected"},
        "explanation": {
            "sw": "Kifaa {device} hakijawasiliana kwa dakika {minutes}.",
            "en": "Device {device} has not communicated for {minutes} minutes.",
        },
        "action": {
            "sw": "Kagua umeme, betri na mtandao wa kifaa.",
            "en": "Check the device power, battery and network coverage.",
        },
    },
}


def render(rule_code: str, part: str, params: dict) -> dict[str, str]:
    """Render one part (title / explanation / action) of a rule message in both languages."""
    entry = MESSAGES[rule_code][part]
    out = {}
    for lang, template in entry.items():
        localized = dict(params)
        crop = params.get("crop")
        if crop in CROP_NAMES:
            localized["crop"] = CROP_NAMES[crop][lang]
        out[lang] = template.format(**localized)
    return out
