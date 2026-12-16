"""Generate realistic synthetic patient data.

Writes two kinds of file:
  fhir-seed/<practice>.json  one FHIR transaction Bundle per GP practice (Organization, Patient, Condition, Observation)
  fhir-seed/referrals.json   which patients were referred to the allergy clinic and how far each
                             referral has got (used by Django's load_fake_referrals)

Usage: python scripts/generate_fake_data.py --seed 42
The same seed always produces the same names, conditions and referrals, which keeps the demo and tests stable.
"""
import argparse
import json
import random
from datetime import date, timedelta
from pathlib import Path

from faker import Faker

OUT = Path(__file__).resolve().parent.parent / "fhir-seed"
MEDICARE_SYSTEM = "http://ns.electronichealth.net.au/id/medicare-number"
SNOMED = "http://snomed.info/sct"

# Three fictional GP practices: FHIR id, name, suburb, number of patients, and the status of each referred patient.
# The status list is fixed so every status appears in the list; which patient gets which status is random.
PRACTICES = [
    {"id": "peninsula", "name": "Peninsula Family Practice", "suburb": "Wentworth Point", "postcode": "2127",
     "nearby": ["Wentworth Point", "Rhodes", "Sydney Olympic Park", "Newington", "Homebush Bay"],
     "patients": 30, "statuses": ["completed", "completed", "completed", "booked", "accepted", "sent", "declined"]},
    {"id": "rhodesbay", "name": "Rhodes Bay Family Clinic", "suburb": "Rhodes", "postcode": "2138",
     "nearby": ["Rhodes", "Concord West", "Liberty Grove", "Meadowbank", "Concord"],
     "patients": 15, "statuses": ["completed", "completed", "booked", "accepted", "sent"]},
    {"id": "ryderoad", "name": "Ryde Road Family Doctors", "suburb": "North Ryde", "postcode": "2113",
     "nearby": ["North Ryde", "Macquarie Park", "Marsfield", "Eastwood", "Ryde"],
     "patients": 15, "statuses": ["completed", "completed", "booked", "sent", "declined"]},
]
POSTCODES = {"Wentworth Point": "2127", "Rhodes": "2138", "Sydney Olympic Park": "2127", "Newington": "2127",
             "Homebush Bay": "2127", "Concord West": "2138", "Liberty Grove": "2138", "Meadowbank": "2114",
             "Concord": "2137", "North Ryde": "2113", "Macquarie Park": "2113", "Marsfield": "2122",
             "Eastwood": "2122", "Ryde": "2112"}

# Sydney is very diverse. en_AU alone gives almost only Anglo names, so mix in other common surnames.
EXTRA_SURNAMES = ["Nguyen", "Tran", "Chen", "Wang", "Li", "Zhang", "Liu", "Kim", "Lee", "Park",
                  "Patel", "Singh", "Sharma", "Khan", "Haddad", "Nasser", "Papadopoulos", "Rossi"]

# Mobile numbers ACMA reserves for use in fiction, so none belongs to a real person
FICTIONAL_MOBILES = ["0491 570 006", "0491 570 156", "0491 570 157", "0491 570 158", "0491 570 159",
                     "0491 570 110", "0491 570 313", "0491 570 737", "0491 571 266", "0491 571 491",
                     "0491 571 804", "0491 572 549", "0491 572 665", "0491 572 983", "0491 573 770",
                     "0491 573 087", "0491 574 118", "0491 574 632", "0491 575 254", "0491 575 789",
                     "0491 576 398", "0491 576 801", "0491 577 426", "0491 577 644", "0491 578 957",
                     "0491 578 148", "0491 578 888", "0491 579 212", "0491 579 760", "0491 579 455"]

# Problems relevant to an allergy clinic (SNOMED CT), with the wording a GP would use in a referral
ALLERGY_PROBLEMS = [
    {"code": "61582004", "display": "Allergic rhinitis", "weight": 30,
     "reason": "Persistent sneezing and blocked nose most mornings, worse in spring. Not controlled with "
               "intranasal steroid. Please assess for aeroallergen sensitisation."},
    {"code": "126485001", "display": "Urticaria", "weight": 20,
     "reason": "Recurrent hives over the last {weeks} weeks, settling within a day. No clear trigger. "
               "Please assess and advise on testing."},
    {"code": "24079001", "display": "Atopic dermatitis", "weight": 15,
     "reason": "Eczema flares despite emollients and topical steroids. Family asks about allergy testing."},
    {"code": "91935009", "display": "Allergy to peanut", "weight": 15,
     "reason": "Lip swelling and hives within minutes of eating peanut. No breathing difficulty. "
               "Adrenaline autoinjector prescribed. Please confirm and advise."},
    {"code": "195967001", "display": "Asthma", "weight": 10,
     "reason": "Asthma with seasonal flares. Wondering about allergic triggers at home."},
    {"code": "40275004", "display": "Contact dermatitis", "weight": 10,
     "reason": "Itchy rash on hands since starting a new job. Please consider patch testing."},
]
# Common GP problems unrelated to allergy, so the patient list looks realistic
OTHER_PROBLEMS = [("38341003", "Hypertensive disorder"), ("44054006", "Diabetes mellitus type 2"),
                  ("55822004", "Hyperlipidaemia"), ("35489007", "Depressive disorder"),
                  ("235595009", "Gastro-oesophageal reflux disease"), ("396275006", "Osteoarthritis")]
PETS = ["Cat", "Dog", "Cat and dog", "None", "None", "None"]

ALLERGENS = ["SPT-CAT", "SPT-DOG", "SPT-HDM", "SPT-GRASS"]


def medicare_number(rng):
    """10-digit Medicare number.

    First digit 2-6; digit 9 is a check digit (weights 1,3,7,9,1,3,7,9, last digit of the sum);
    digit 10 is the IRN.
    """
    digits = [rng.randint(2, 6)] + [rng.randint(0, 9) for _ in range(7)]
    check = sum(d * w for d, w in zip(digits, [1, 3, 7, 9, 1, 3, 7, 9])) % 10
    return "".join(map(str, digits)) + str(check) + str(rng.randint(1, 9))


def age_for_allergy(rng):
    """Allergy clinic patients skew younger: pick an age from weighted age bands."""
    band = rng.choices([(2, 12), (13, 25), (26, 45), (46, 75)], weights=[30, 25, 30, 15])[0]
    return rng.randint(*band)


def make_patient(fake, rng, practice, pid, age=None):
    sex = rng.choice(["female", "male"])
    given = fake.first_name_female() if sex == "female" else fake.first_name_male()
    family = rng.choice(EXTRA_SURNAMES) if rng.random() < 0.35 else fake.last_name()
    age = age if age is not None else rng.randint(1, 90)
    birth = date.today() - timedelta(days=age * 365 + rng.randint(0, 364))
    suburb = rng.choice(practice["nearby"])
    return {
        "resourceType": "Patient",
        "id": pid,
        "identifier": [{"system": MEDICARE_SYSTEM, "value": medicare_number(rng)}],
        "name": [{"family": family, "given": [given]}],
        "gender": sex,
        "birthDate": birth.isoformat(),
        "telecom": [{"system": "phone", "use": "mobile", "value": rng.choice(FICTIONAL_MOBILES)}],
        "address": [{"line": [fake.street_address()], "city": suburb, "state": "NSW",
                     "postalCode": POSTCODES[suburb], "country": "AU"}],
        "managingOrganization": {"reference": f"Organization/{practice['id']}"},
    }


def condition(pid, n, code, display, text=None):
    return {"resourceType": "Condition", "id": f"{pid}-c{n}",
            "clinicalStatus": {"coding": [{"system": "http://terminology.hl7.org/CodeSystem/condition-clinical",
                                           "code": "active"}]},
            "subject": {"reference": f"Patient/{pid}"},
            "code": {"coding": [{"system": SNOMED, "code": code, "display": display}], "text": text or display}}


def pets_observation(pid, value):
    return {"resourceType": "Observation", "id": f"{pid}-pets", "status": "final",
            "category": [{"coding": [{"system": "http://terminology.hl7.org/CodeSystem/observation-category",
                                      "code": "social-history"}]}],
            "code": {"text": "Household pets"},
            "subject": {"reference": f"Patient/{pid}"}, "valueString": value}


def christine():
    """The demo patient: written by hand, not random."""
    pid = "christine"
    patient = {
        "resourceType": "Patient", "id": pid,
        "identifier": [{"system": MEDICARE_SYSTEM, "value": "4123456721"}],
        "name": [{"family": "Xu", "given": ["Christine"]}],
        "gender": "female", "birthDate": "1997-04-12",
        "telecom": [{"system": "phone", "use": "mobile", "value": "0491 570 156"}],
        "address": [{"line": ["12 Footbridge Boulevard"], "city": "Wentworth Point", "state": "NSW",
                     "postalCode": "2127", "country": "AU"}],
        "managingOrganization": {"reference": "Organization/peninsula"},
    }
    rash = condition(pid, 1, "271807003", "Eruption of skin", "Red patches on skin in hot weather, not itchy")
    return [patient, rash, pets_observation(pid, "Cat and dog")]


def wheals_for(rng, problem):
    """Skin prick test results: mostly negative; allergens linked to the problem are more likely to be positive."""
    result = {}
    for code in ALLERGENS:
        likely = problem["code"] in ("61582004", "195967001") and code in ("SPT-HDM", "SPT-GRASS")
        positive = rng.random() < (0.6 if likely else 0.15)
        result[code] = rng.randint(3, 9) if positive else rng.choice([0, 0, 0, 1, 2])
    return result


def build(seed):
    rng = random.Random(seed)
    fake = Faker("en_AU")
    fake.seed_instance(seed)
    referrals = []
    for practice in PRACTICES:
        entries = [{"resourceType": "Organization", "id": practice["id"], "name": practice["name"],
                    "address": [{"city": practice["suburb"], "state": "NSW", "postalCode": practice["postcode"]}]}]
        if practice["id"] == "peninsula":
            entries += christine()
        statuses = practice["statuses"][:]
        rng.shuffle(statuses)
        referred = set(rng.sample(range(practice["patients"]), len(statuses)))
        for i in range(practice["patients"]):
            pid = f"{practice['id']}-{i + 1:03d}"
            if i in referred:
                problem = rng.choices(ALLERGY_PROBLEMS, weights=[p["weight"] for p in ALLERGY_PROBLEMS])[0]
                patient = make_patient(fake, rng, practice, pid, age=age_for_allergy(rng))
                entries += [patient, condition(pid, 1, problem["code"], problem["display"])]
                entries.append(pets_observation(pid, rng.choice(PETS)))
                status = statuses.pop()
                referrals.append({
                    "patient_fhir_id": pid,
                    "practice": practice["id"],
                    "reason": problem["reason"].format(weeks=rng.randint(3, 12)),
                    "status": status,
                    "urgency": None if status in ("sent", "declined") else rng.choice(["routine", "routine", "soon"]),
                    "days_ago": rng.randint(1, 4) if status == "sent" else rng.randint(5, 60),
                    "wheals": wheals_for(rng, problem) if status == "completed" else None,
                })
            else:
                patient = make_patient(fake, rng, practice, pid)
                entries.append(patient)
                for n, (code, display) in enumerate(rng.sample(OTHER_PROBLEMS, rng.randint(0, 2)), start=1):
                    entries.append(condition(pid, n, code, display))
        bundle = {"resourceType": "Bundle", "type": "transaction",
                  "entry": [{"resource": r, "request": {"method": "PUT", "url": f"{r['resourceType']}/{r['id']}"}}
                            for r in entries]}
        (OUT / f"{practice['id']}.json").write_text(json.dumps(bundle, indent=2))
        print(f"{practice['name']}: {sum(1 for r in entries if r['resourceType'] == 'Patient')} patients")
    (OUT / "referrals.json").write_text(json.dumps(referrals, indent=2))
    print(f"{len(referrals)} referrals")


if __name__ == "__main__":
    parser = argparse.ArgumentParser()
    parser.add_argument("--seed", type=int, default=42)
    build(parser.parse_args().seed)