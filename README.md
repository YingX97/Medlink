# MedLink

A small GP-to-specialist eReferral system with patient self-booking, built with Django, Vue 3, PostgreSQL, FHIR R4 and HL7 v2, and deployed on Azure.

> All patients, doctors, clinics and identifiers in this repository are synthetic. This is a learning project, not a medical device, and must not be used with real patient data.

## About this project

I built MedLink to get familiar with the Australian health system and the standards its software uses: FHIR for exchanging patient records and HL7 v2 for sending results between providers.

The system mimics a GP-to-specialist referral, based on my own experience of being referred from a GP to an allergy specialist. It covers the whole journey: the GP refers, the specialist accepts, the patient books, the specialist runs a skin prick test, and the results return to the GP.

The goal is to make this journey easier for GPs and specialists, and clearer for patients, who often do not know what happens to a referral after they leave the GP's room.

## Aims

1. **Make referrals easier for GPs**: pull the patient's details and history from the practice record instead of retyping them, and see where every referral is up to.
2. **Make triage easier for specialists**: one inbox for referrals from many GP practices, with the information needed to accept and set urgency.
3. **Keep patients informed**: tell patients by text message when their referral is accepted, and let them book their own appointment from a link instead of phoning the clinic.
4. **Use the standards Australian health software uses**: FHIR R4 for patient records and referrals, HL7 v2 for results.
5. **Protect privacy by design**: use only synthetic data, and make sure each practice sees only its own patients and referrals.

## Features

### For GPs

- Search for a patient in the practice record and import their details and history over FHIR
- Send a referral with a reason and a photo or report attached
- See all referrals in one list, filtered by status
- Follow each referral on a timeline: sent, accepted, booked, completed
- Message the specialist about a referral
- Receive skin prick test results and the specialist letter as correspondence

### For specialists

- See referrals from several GP practices in one inbox, filtered by status and practice
- Review the reason, history and attachments, then accept with an urgency (routine or soon) or decline
- Accepting sends the patient a booking link automatically
- Message the referring GP
- Enter skin prick test results and a letter, which are sent back to the GP as an HL7 message

### For patients

- Get a text message when the specialist accepts the referral
- Open a one-time link on their phone, see who the referral is from and which clinic accepted it, and choose an appointment time
- No account, password or phone call needed

### For other systems

- Read any referral as a FHIR R4 `ServiceRequest`

## Architecture

```mermaid
flowchart LR
    Doctors["Vue 3 app<br/>GPs and specialists"] -->|REST| API
    Patient["Booking page<br/>/book/&lt;token&gt;"] -->|REST| API
    Other["Other systems"] -->|GET /fhir/ServiceRequest| API
    subgraph API["Django + DRF (Azure App Service)"]
        Ref["referrals app<br/>models, API, timeline"]
        FHIR["fhir/<br/>import and export"]
        HL7["hl7/<br/>ORU^R01 out and in"]
    end
    Ref --> DB[("PostgreSQL")]
    FHIR -->|FHIR R4| HAPI["HAPI FHIR server<br/>simulated GP records"]
    HL7 <-->|HL7 v2| Box["outbox / inbox<br/>simulated secure messaging"]
```

## Tech stack

| Layer | Technology |
| --- | --- |
| Backend | Python 3.12, Django 5, Django REST Framework, token authentication |
| Database | PostgreSQL 16 |
| Frontend | Vue 3, Vite, TypeScript, Pinia, Vue Router, axios |
| FHIR | HAPI FHIR server (Docker), `fhir.resources` for validation |
| HL7 v2 | `hl7` Python library |
| Synthetic data | Faker (`en_AU`) and a custom generator |
| Testing | pytest, pytest-django, Vitest |
| Cloud | Azure App Service, Azure Database for PostgreSQL, Azure Container Apps, Azure Static Web Apps |

## Healthcare standards

| Standard | Where | Resources and messages |
| --- | --- | --- |
| FHIR R4 | Importing patients from the GP system | `Patient`, `Condition`, `Observation`, `Organization` |
| FHIR R4 | Exporting referrals | `ServiceRequest` |
| HL7 v2.4 | Sending results to the GP | `ORU^R01`, with one `OBX` per allergen and the letter as formatted text |
| SNOMED CT | Coding conditions | e.g. 61582004 Allergic rhinitis, 126485001 Urticaria |

## Synthetic data

`scripts/generate_fake_data.py` creates realistic but fake patients for three GP practices:

- Names that reflect Sydney's diversity, and ages weighted toward younger patients for allergy referrals
- Real suburbs and postcodes near each practice, with made-up street addresses
- Medicare numbers with a valid check digit, so validation code can be tested
- Mobile numbers only from the ACMA list reserved for fiction, so none belong to real people
- SNOMED CT coded conditions and plausible skin prick test results
- Referrals in every status: sent, waiting for the patient to book, booked, completed and declined
- A fixed random seed, so every run produces the same people
