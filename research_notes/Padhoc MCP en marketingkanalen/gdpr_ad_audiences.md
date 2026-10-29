# GDPR / Dutch AVG position on uploading customer lists (hashed e-mail / phone) to ad platforms

Scope: Meta Custom Audiences (customer list), Google Customer Match, LinkedIn Matched Audiences; EU and Netherlands; state of play as of 2026-10-27. Background research, not legal advice. Sources are dated where a date was available; "accessed 2026-10-27" means the page showed no publication date.

## 1. Is a SHA-256 hashed e-mail address personal data (pseudonymised, not anonymous)?

### Takeaway
For the advertiser (Fanalists or a club), a hashed e-mail stays personal data: it holds the clear-text address. For the ad platform it is also personal data, because the platform holds the same addresses and can hash them to match, and matching is the whole point of the upload. The 2025 CJEU ruling in EDPS v SRB made pseudonymisation "relative" to the recipient, but that helps only a recipient with no realistic means to re-identify. An ad platform is the opposite case. Treat the upload as a disclosure of personal data with full GDPR obligations.

### Cited Findings
- GDPR recital 26: pseudonymised data "which could be attributed to a natural person by the use of additional information should be considered to be information on an identifiable natural person". Identifiability takes account of "all the means reasonably likely to be used… either by the controller or by another person". Art. 4(5) defines pseudonymisation as processing so that data can no longer be attributed to a person "without the use of additional information", kept separately. — [GDPR, Regulation (EU) 2016/679, 27 Apr 2016, EUR-Lex](https://eur-lex.europa.eu/eli/reg/2016/679/oj)
- CJEU, EDPS v SRB (C-413/23 P), judgment of 4 Sep 2025. The Court set aside the General Court's T-557/20 judgment and referred the case back. — [EUR-Lex notice, OJ C/2025/5551](https://eur-lex.europa.eu/eli/C/2025/5551/oj/eng)
- Holdings as summarised by FPF (blog 31 Oct 2025, updated 27 Jun 2026):
  - Pseudonymised data stays personal for the controller holding the re-identification key (para. 76).
  - It may not be personal for a recipient that has no reasonable means of re-identification (para. 77).
  - Pseudonymised data "must not be regarded as constituting, in all cases and for every person, personal data" (para. 86).
  - The duty to inform data subjects about recipients applies "at the time when personal data are obtained". It is assessed from the original controller's point of view, whether or not the recipient can re-identify (paras. 102, 112).
  - A dataset can still be personal if the recipient has reasonable means to re-identify.
  - [FPF, "Rethinking Personal Data: The CJEU's Contextual Turn in EDPS vs. SRB" (31 Oct 2025)](https://fpf.org/blog/rethinking-personal-data-the-cjeus-contextual-turn-in-edps-vs-srb/)
- Law-firm reading: the Court rejected the EDPS/EDPB "absolute" view that pseudonymised data is always personal data. It is the first judgment to say expressly that strongly pseudonymised data can be personal for the original controller but not for the recipient. Open question: whether Art. 28 GDPR applies to pseudonymised data in controller-processor relationships. — [Bird & Bird (2025)](https://cm.twobirds.com/en/insights/2025/eu-the-srb-decision-a-new-era-for-personal-data-and-data-processing-agreements); [Clifford Chance (Sep 2025)](https://www.cliffordchance.com/insights/resources/blogs/talking-tech/en/articles/2025/09/pseudonymized-data-after-edps-v-srb.html); [A&O Shearman (2025)](https://www.aoshearman.com/en/insights/ao-shearman-on-data/cjeu-clarifies-concept-of-personal-data-for-a-transfer-of-pseudonymised-data-to-third-parties)
- IAB Europe (C-604/22): the CJEU confirmed the broad scope of personal data, including information that allows singling out (the TC String). SRB did not depart from that test. — [FPF (31 Oct 2025)](https://fpf.org/blog/rethinking-personal-data-the-cjeus-contextual-turn-in-edps-vs-srb/)
- EDPB Guidelines 01/2025 on pseudonymisation:
  - Adopted 16 Jan 2025 for public consultation, which was extended to 14 Mar 2025.
  - They introduce the "pseudonymisation domain" and "pseudonymisation secrets" (keys or lookup tables). The EDPB's position is that pseudonymised data remains personal data.
  - I could not confirm that a final version has been published.
  - [EDPB consultation page (Jan 2025)](https://www.edpb.europa.eu/our-work-tools/documents/public-consultations/2025/guidelines-012025-pseudonymisation_en); [Hunton summary (2025)](https://www.hunton.com/insights/publications/edpb-advises-on-pseudonymisation-for-gdpr-compliance)
- Article 29 WP Opinion 05/2014 on anonymisation treats hashing as a pseudonymisation technique, not anonymisation. This is secondary reporting; I did not re-read the opinion itself. — [Kancelaria Skarbiec (undated)](https://kancelaria-skarbiec.pl/en/hashing-pseudonymization-personal-data-protection/)
- Technical point: the space of e-mail addresses is small (about 5 billion) and unsalted hashes need no key, so hashed e-mails can be reversed cheaply by dictionary attack. The authors argue that e-mail hashing does not even meet the GDPR definition of pseudonymisation. — [Princeton CITP, "Four cents to deanonymize" (9 Apr 2018)](https://blog.citp.princeton.edu/2018/04/09/four-cents-to-deanonymize-companies-reverse-hashed-email-addresses/)
- US FTC blog "No, hashing still doesn't make your data anonymous" (24 Jul 2024). In the BetterHelp case, hashing was pointless once Facebook received the data, because Facebook could match it to users. Non-EU, but persuasive on the technical facts. — [Syrenis summary (2024)](https://syrenis.com/resources/blog/ftc-hashing-does-not-anonymize-personal-data/)
- BayLDA (Bavarian DPA), 2017/2018 Custom Audiences audit: it did not accept Facebook's hashing as effective anonymisation, because Facebook can compare hash values and so identify its own users. — [jun.legal / Dr. Datenschutz PDF (31 Jan 2018)](https://www.jun.legal/wp-content/uploads/31012018_DR_Datenschutzkonformer-Einsatz-von-Facebook-Custom-Audience.pdf); [Dr. Datenschutz on BayLDA (2018)](https://www.dr-datenschutz.de/baylda-ueberprueft-facebook-custom-audiences-und-positioniert-sich/)
- CNIL decision of 30 Dec 2025 (customer-list transfer to a social network):
  - It treated the transfer of loyalty members' e-mails and phone numbers to the network as processing of personal data that needed a legal basis.
  - It also flagged that SHA-256 was unsuitable for password storage in the same company. That finding is about passwords, not the audience upload.
  - The CNIL page does not say whether the uploaded data was hashed.
  - [CNIL (published 22 Jan 2026)](https://cnil.fr/fr/transmission-de-donnees-un-reseau-social-des-fins-publicitaires-sanction)
- Digital Omnibus (state of play in 2026):
  - The Commission's Nov 2025 proposal would have amended the personal-data definition along "relative" lines.
  - The Council removed the revised definition in Feb 2026 — [Freevacy/Euractiv (Feb 2026)](https://www.freevacy.com/news/euractiv/council-removes-revised-definition-of-personal-data-from-gdpr-omnibus/7147).
  - The EDPB/EDPS joint opinion said the proposal "seems to go further than the recent CJEU case law". The EP rapporteur (Kaljurand) wants the definition kept intact. Parliament faces 1,840 amendments — [euperspectives (Aug 2026)](https://euperspectives.eu/2026/08/after-1840-amendemnts-the-eu-fight-over-data-will-begin/); [EDRi open letter (Sep 2026)](https://edri.org/our-work/simplification-for-whom-open-letter-uphold-gdpr-protections-in-data-omnibus/).
  - The Council's 3rd compromise text (27 May 2026) still contains pseudonymisation-related recital wording — [Council compromise text (27 May 2026)](https://wiki.ztfr.eu/images/d/dc/EU_Council_Omnibus_Third_Compromise_text_May_27_2026.pdf).
  - Not adopted as of the sources found.

### Inferences
- Even on the most permissive (SRB "relative") reading, a hashed customer list is personal data at both ends of an ad-platform upload:
  - For the club or Fanalists, because it holds the clear text.
  - For Meta, Google and LinkedIn, because each holds the same identifiers in clear text and hashes them precisely in order to match. That is the "additional information" and the "means reasonably likely to be used".
  - SRB does not move ad-platform matching out of the GDPR.
- SRB paras. 102–112 independently require the advertiser to tell data subjects, at collection, that their data will go to the ad platform. This holds whatever the platform can do with the hash.
- Padhoc should label hashing as a security and data-minimisation measure (Art. 25/32), never as anonymisation. UI and docs should not say "anonymised" or "no personal data leaves".
- A pending Omnibus change is unlikely to change this analysis for ad matching, because the recipient's ability to re-identify is inherent in the use case.

### Gaps
- No final EDPB pseudonymisation guidelines text was located; I could not confirm whether the annex discusses hashed e-mail matching specifically.
- The SRB paragraph numbers come from FPF's summary; I did not read the CURIA full text.
- The Omnibus outcome in trilogues after Sep 2026 is unknown.

## 2. EDPB Guidelines 8/2020: list-based targeting, joint controllership, legal basis

### Takeaway
The EDPB treats list-based targeting (Custom Audiences, Customer Match) as joint controllership between advertiser and platform, from upload through matching, display and reporting. On legal basis it gives a two-sided answer:
- A contact who never became a customer and was not told about social-media advertising: legitimate interest fails and the use is likely incompatible (Example 2).
- An existing customer told at collection that their e-mail would be used for advertising via social media about related services, and offered an objection at that moment: legitimate interest "might" work (Example 3).

Meta's current contract says the opposite on roles: Meta is the advertiser's processor for EU customer-list matching. This conflict is not resolved.

### Cited Findings
- Version: Guidelines 8/2020 v2.0 were adopted 13 Apr 2021 after consultation. v2.1 (7 Jul 2021) amended only the references to Guidelines 07/2020. — [EDPB Guidelines 8/2020 v2.0 PDF](https://edpb.europa.eu/system/files/2021-04/edpb_guidelines_082020_on_the_targeting_of_social_media_users_en.pdf)
- Definition (§5.2.2): "'list-based' targeting occurs where a targeter uploads pre-existing lists of personal data (such as e-mail addresses or phone numbers) for the social media provider to match against the information on the platform". Matched users are added to or excluded from the audience. The provider may let the targeter "check" the list before finalising it, "meaning that some processing takes place even before the audience has been created". — [EDPB Guidelines 8/2020 v2.0, §5.2.2](https://edpb.europa.eu/system/files/2021-04/edpb_guidelines_082020_on_the_targeting_of_social_media_users_en.pdf)
- Example 2 (Ms Jones): she e-mailed Bank X for a mortgage appointment and did not become a customer; the bank uploads her e-mail for targeting. Example 3 (Mr Lopez): an existing customer, told at collection that (a) his e-mail would be used for advertising of offers linked to services he already uses, and (b) he could object at any time. — [same](https://edpb.europa.eu/system/files/2021-04/edpb_guidelines_082020_on_the_targeting_of_social_media_users_en.pdf)
- Roles:
  - The bank is sole controller for the initial collection.
  - "Joint controllership exists in relation to the processing operations for which the social media provider and the targeter jointly determine the purposes and means, in this case, uploading unique identifiers related to the intended audience, matching, selection of targeting criteria and subsequent display of the advertisement, as well as any reporting relating to the targeting campaign."
  - Joint control "begins with the transmission of the personal data" and normally ends after reporting. It can extend to deletion if the targeter keeps participating.
  - [same](https://edpb.europa.eu/system/files/2021-04/edpb_guidelines_082020_on_the_targeting_of_social_media_users_en.pdf)
- Legal basis, Example 2: "Article 6(1)f GDPR does not provide an appropriate legal basis". There is "no reasonable expectation" of re-targeting, and an Art. 6(4) compatibility test "would likely lead to the outcome that this processing is not compatible". — [same](https://edpb.europa.eu/system/files/2021-04/edpb_guidelines_082020_on_the_targeting_of_social_media_users_en.pdf)
- Legal basis, Example 3: the targeter "might be able to rely on legitimate interest", taking into account that the customer was:
  - (a) informed that his e-mail "may be used for purposes of advertising via social media for services linked to the one used";
  - (b) shown ads for similar services;
  - (c) "given the ability to object prior to the processing, at the moment where the personal data were collected".

  The EDPB adds that fulfilling Art. 13/14 information duties "is not a transparency measure to be taken into consideration for the weighing of interests". — [same](https://edpb.europa.eu/system/files/2021-04/edpb_guidelines_082020_on_the_targeting_of_social_media_users_en.pdf)
- ePrivacy overlay: footnote 67 says that where e-mail addresses are used to send direct marketing, Art. 13 of the ePrivacy Directive must also be considered. — [same](https://edpb.europa.eu/system/files/2021-04/edpb_guidelines_082020_on_the_targeting_of_social_media_users_en.pdf)
- Joint arrangement (Art. 26) and purpose limitation:
  - The targeter must ensure the uploaded data is "not … further used by the social media provider in a manner that is incompatible with those purposes, unless the valid consent of the data subject has been obtained".
  - In Example 3 the bank should include provisions in the joint arrangement that the e-mail address is not used for other purposes.
  - The bank must inform the customer "that his email address will be used for advertising, via the social media provider".
  - The platform remains responsible for Art. 14(4) information if it processes further.
  - In list-based targeting the targeter "has voluntarily caused the collection and transmission stage", which should be reflected in the allocation of responsibility.
  - [same, §6–7](https://edpb.europa.eu/system/files/2021-04/edpb_guidelines_082020_on_the_targeting_of_social_media_users_en.pdf)
- Case-law basis: the guidelines rely on Wirtschaftsakademie (C-210/16, 5 Jun 2018: a fan-page administrator is joint controller with Facebook; joint responsibility does not require access to the data, para. 38) and Fashion ID (C-40/17, 29 Jul 2019: joint control limited to the operations whose purposes and means are jointly determined, i.e. collection and transmission, paras. 74–76, 85, 107). — [EDPB Guidelines 8/2020 v2.0, fns. citing C-210/16 and C-40/17](https://edpb.europa.eu/system/files/2021-04/edpb_guidelines_082020_on_the_targeting_of_social_media_users_en.pdf)
- Conflicting contractual position: Meta's Custom Audiences Terms (customer list), effective 3 Dec 2025, say the advertiser is controller and Meta acts as processor under Meta's Data Processing Terms. For EU/EEA territories Meta Platforms Ireland Ltd is the processor. — [Meta Custom Audiences Terms (effective 3 Dec 2025)](https://www.facebook.com/legal/terms/customaudience)
- Earlier German view: VG Bayreuth (B 1 S 18.105, 8 May 2018, pre-GDPR law) treated the upload as a transfer of function (Funktionsübertragung), not processing on behalf of the advertiser. — [legal-patent.com summary](https://legal-patent.com/?p=14092); [IHK Bayreuth](https://www.ihk.de/bayreuth/hauptnavigation/service/recht/datenschutz/facebook-custom-audience-nur-mit-einwilligung-4439738)
- Dutch practitioner reading (DDMA lawyer in Emerce, on the 2020 draft): advertiser and platform are jointly responsible from upload to reporting; consent is not always required; the advertiser must reason out and document its choice of legal basis in advance. — [Emerce (c. 2020)](https://www.emerce.nl/?p=3134479)

### Inferences
- The roles question is contested. EDPB says joint controllers (Art. 26 arrangement, shared liability); Meta's contract says processor (Art. 28); a German court in 2018 said neither. Conservative approach: treat it as joint controllership for liability and transparency, and keep the platform's processor or DPA terms on file as well.
- Either way, the advertiser alone carries the burden of the legal basis for collection and transmission. Padhoc's evidence is about exactly that stage.
- Fanalists' situation is between the two EDPB examples. Fans gave an explicit e-mail opt-in, which suggests a relationship. But the opt-in text (as described) does not say "advertising via social media". Under the EDPB's own criteria, legitimate interest would need notice at collection that names social-media advertising, plus an objection offered at that moment.
- The EDPB's "ads for services linked to those already used" criterion matters for clubs. Club merchandise and tickets to existing fans is closer to Example 3; sponsor or third-party offers are closer to Example 2.

### Gaps
- I did not find whether the EDPB has updated or replaced Guidelines 8/2020 after 2021. Its legitimate-interest guidelines 1/2024 (8 Oct 2024, for consultation) may refine the analysis; I did not confirm whether they are final.
- No DPA or court decision found that rules on whether Meta's processor framing is valid under the GDPR for customer-list matching.

## 3. Legal basis: consent vs legitimate interest; DPAs; does an e-mail opt-in cover ad uploads; transparency; Art. 21

### Takeaway
An e-mail marketing opt-in does not cover uploading to Meta, Google or LinkedIn. The CNIL fined a retailer EUR 3.5m on 30 Dec 2025 for exactly this, in a decision adopted with 16 other DPAs: loyalty members' e-mail/SMS consent was relied on for social-network targeting.

Legitimate interest is legally possible: the EDPB's Example 3, and KNLTB (Oct 2024) confirmed purely commercial interests can qualify. But it is fragile and German DPAs have historically required consent. Google's EEA Customer Match rules require "GRANTED" consent signals in any case.

Practical conclusion: a separate, specific, informed consent (or at minimum specific notice plus an objection option at collection) for "advertising via ad platforms". The Art. 21(2)–(3) right to object to direct marketing is absolute and must be honoured before every upload.

### Cited Findings
- CNIL, decision SAN-2025-017 of 30 Dec 2025, published 22 Jan 2026:
  - Fine of EUR 3.5m, adopted with 16 European counterpart DPAs.
  - From Feb 2018 the company sent e-mails and/or phone numbers of loyalty members to a social network for targeted ads; more than 10.5m people were affected.
  - The company relied on consent collected at loyalty sign-up for e-mail/SMS marketing. The CNIL found it invalid: the form did not mention sharing with a social network, and the privacy documents omitted the purpose or did not explain it clearly. Consent was not explicit or informed.
  - A clear, purpose-specific tick box would have been valid.
  - Other breaches: Arts. 12–13 (purposes not linked to legal bases, ad purpose and retention not stated); Art. 35 (no DPIA despite high volume and data matching); cookies.
  - The CNIL did not name the company.
  - [CNIL (22 Jan 2026)](https://cnil.fr/fr/transmission-de-donnees-un-reseau-social-des-fins-publicitaires-sanction)
- Secondary sources on the CNIL decision:
  - Haerting reports the company was Intersport. This is not confirmed by the CNIL. — [Haerting, "Follow the rule of law" ep. 170 (2026)](https://haerting.de/en/insights/follow-the-rule-of-law-episode-170/)
  - Journal du Net: the CNIL "takes care not to rule" on whether consent is the only possible basis for social-network targeting. It judged the consent the retailer chose, and the EDPB guidelines still allow legitimate interest for targeting customers under conditions. — [Journal du Net (2026)](https://www.journaldunet.com/retail/1548053-ciblage-publicitaire-sur-les-reseaux-sociaux-opt-in-ou-opt-out/)
- Germany:
  - VG Bayreuth (8 May 2018, B 1 S 18.105) upheld a BayLDA order banning an online shop from using Facebook Custom Audiences from a customer list without prior consent. The Bavarian VGH upheld it.
  - The BayLDA position: customer-list Custom Audiences are lawful only on the basis of informed consent.
  - Decided under the old BDSG; commentators expected the same result under the GDPR.
  - [IHK Bayreuth](https://www.ihk.de/bayreuth/hauptnavigation/service/recht/datenschutz/facebook-custom-audience-nur-mit-einwilligung-4439738); [Dr. Datenschutz on VG Bayreuth (2018)](https://www.dr-datenschutz.de/vg-bayreuth-bestaetigt-facebook-custom-audiences-ist-rechtswidrig/); [Dr. Datenschutz on BayLDA (2018)](https://www.dr-datenschutz.de/baylda-ueberprueft-facebook-custom-audiences-und-positioniert-sich/)
- DSK (German DPA conference) Orientierungshilfe Direktwerbung (Feb 2022): accepts Art. 6(1)(f) as well as consent for direct marketing generally. It points to the separate OH Telemedien (Dec 2021) for online matters. I found no passage on Custom Audiences specifically. — [DSK OH Werbung (Feb 2022)](https://datenschutzkonferenz-online.de/media/oh/OH-Werbung_Februar%202022_final.pdf)
- CJEU, KNLTB (C-621/22), 4 Oct 2024:
  - Facts: a Dutch tennis federation, fined EUR 525,000 by the Dutch AP, shared member data with sponsors for marketing without consent.
  - Holding: a purely commercial interest can be a legitimate interest, contrary to the AP's long-held view. Necessity and balancing remain strict, including whether a less intrusive approach (e.g. informing members and asking whether they want their data shared) would do. The final decision was left to the Dutch court.
  - [Greek DPA copy of the judgment (Oct 2024)](https://collab.dpa.gr/wp-content/uploads/2024/10/CJEU_C%E2%80%91621.22-Koninklijke-Nederlandse-Lawn-Tennisbond_en.pdf); [CMS NL (Oct 2024)](https://cms.law/en/nld/legal-updates/european-court-overrules-dutch-data-protection-authority-a-purely-commercial-interest-can-constitute-a-lawful-basis-for-the-processing-of-personal); [Hogan Lovells (Oct 2024)](https://www.hlc.com/en/publications/cjeu-clears-the-air-dutch-dpas-interpretation-of-legitimate-interests-is-too-strict); [AKD on the AP fine](https://akd.eu/insights/dutch-data-protection-authority-fines-dutch-tennis-federation)
- Netherlands, VoetbalTV: a Dutch court annulled the AP's fine against VoetbalTV (amateur-football video platform), holding that the AP had misapplied "legitimate interest". The search summary says the appeal court upheld that outcome; I did not verify the court names or dates. — [Dirkzwager (undated)](https://www.dirkzwager.nl/kennis/artikelen/scheidsrechter-autoriteit-persoonsgegevens-teruggefloten-in-kwestie-voetbaltv)
- CJEU, Meta v Bundeskartellamt (C-252/21), 4 Jul 2023:
  - Personalised advertising can in principle be a legitimate interest.
  - The controller must weigh the user's reasonable expectations and the scale and impact of the processing.
  - Here users' interests prevailed over Meta's interest in personalised advertising. Commentators read this as ruling out Art. 6(1)(f) for Meta's own large-scale ad personalisation.
  - [William Fry (Jul 2023)](https://www.williamfry.com/knowledge/adtech-update-cjeu-landmark-data-protection-ruling-for-online-and-behavioural-advertising/); [Clifford Chance (Jul 2023)](https://www.cliffordchance.com/content/dam/cliffordchance/briefings/2023/07/european-court-of-justice-in-facebook-ruling-clarifies-interplay-between-eu-competition-law-and-data-protections-enforcement.pdf)
- CJEU, Inteligo Media (C-654/23), 13 Nov 2025:
  - For e-mail direct marketing, the ePrivacy rules (Art. 13 ePrivacy Directive, the soft opt-in) are specific. Where e-mail marketing meets Art. 13(2), commentators read the Court as saying no separate GDPR Art. 6 basis is needed for sending.
  - Creating a free account can count as a "sale" for the soft opt-in.
  - This concerns sending e-mails, not disclosing lists to third parties.
  - [Matheson (Nov 2025)](https://www.matheson.com/insights/cjeu-clarifies-direct-marketing-rules-under-eprivacy-directive/); [Reed Smith (Nov 2025)](https://viewpoints.reedsmith.com/post/102luvt/ecj-rules-on-soft-opt-in-for-freemium-newsletters-no-separate-gdpr-legal-basis-r); [ICTRecht (2025)](https://www.ictrecht.nl/en/blog/inteligo-media-simplification-of-direct-marketing-rules-and-beyond)
- GDPR text:
  - Art. 21(2): the data subject may object at any time to processing for direct marketing, including related profiling.
  - Art. 21(3): after an objection the data "shall no longer be processed for such purposes".
  - Art. 21(4): the right must be brought to the data subject's attention explicitly, at the latest at first communication.
  - Recital 47: direct marketing "may be regarded as carried out for a legitimate interest".
  - Art. 7(3): consent can be withdrawn as easily as given.
  - Art. 13(1)(e): recipients must be disclosed.
  - [GDPR, EUR-Lex](https://eur-lex.europa.eu/eli/reg/2016/679/oj)
- Meta's contract also requires that the advertiser must not use data of people who used an opt-out the advertiser provides, and must remove them from the audience if they opt out later (clause 4). It warrants "all necessary rights, permissions, and a legal basis" (clause 1). — [Meta Custom Audiences Terms (effective 3 Dec 2025)](https://www.facebook.com/legal/terms/customaudience)
- Market practice: some EU advertisers state consent as their legal basis for Meta Custom Audiences, LinkedIn Matched Audiences and Google Customer Match together. This is one company's choice, not a rule. — [Rational AG data-protection notice (accessed 2026-10-27)](https://www.rational-online.com/en_us/data-protection)

### Inferences
- Fanalists' "explicit opt-in for marketing e-mail" is a channel-specific consent under Art. 11.7 Telecommunicatiewet / ePrivacy Art. 13. Uploading to an ad platform is not "electronic mail", so that consent does not reach it, and Inteligo does not help.
- The upload needs its own GDPR Art. 6 basis and specific transparency (recipient named, purpose "advertising via [platform]"). The CNIL Dec 2025 decision is the closest on-point enforcement and goes against reusing an e-mail opt-in.
- Options in order of legal robustness:
  1. A separate, unbundled consent ("show me club offers on Meta/Google/LinkedIn based on my e-mail address"), recorded per platform or at least per "ad platforms" category. This is required in practice for Google EEA (see Q4).
  2. Legitimate interest for existing customers. Needs notice at collection naming social-media advertising, related offers only, an objection option at collection and in every message, and a documented LIA. Defensible after EDPB Example 3 and KNLTB, but contested. German DPAs and the CNIL decision push towards consent, and the Dutch AP's historical stance was strict.
- Sponsor or third-party offers (common in football) look like KNLTB/Example 2 territory and should be treated as consent-only.
- Art. 21 objections and consent withdrawals must act as a hard suppression that applies to every future upload. They must also trigger removal from audiences already on the platform. Meta's terms require this, and Google keeps already-uploaded consented users until they are removed.

### Gaps
- I found no Dutch AP publication or decision specifically on Custom Audiences, Customer Match or hashed-list matching. I also found no updated AP "normuitleg gerechtvaardigd belang" after KNLTB.
- The final national outcome of KNLTB (CBb / Rechtbank Midden-Nederland) after the CJEU ruling was not found.
- Belgian DPA Recommendation 01/2025 on direct marketing exists and may address social-media targeting; not read. [GBA/APD aanbeveling 01/2025](https://autoriteprotectiondonnees.be/publications/aanbeveling-01-2025-over-de-verwerking-van-persoonsgegevens-bij-direct-marketing.pdf)
- No BayLDA decision after 2018 specific to customer lists was found.

## 4. DMA and platform rules: Google EU User Consent Policy and Customer Match consent fields; Meta Custom Audience terms; LinkedIn; Meta EU ad-model changes

### Takeaway
- **Google:** since March 2024, every EEA Customer Match upload must carry two consent signals, `ad_user_data` and `ad_personalization`, both GRANTED. UNSPECIFIED is treated as no consent and DENIED returns an error. The EU User Consent Policy also requires consent records, revocation instructions and naming each party.
- **Meta:** the advertiser warrants it has a legal basis and must honour opt-outs. Meta acts as EU processor (Meta Platforms Ireland) and deletes list data after matching.
- **LinkedIn:** hashes in the browser and deletes uploaded lists within 30 days; I did not find its EU role or terms.
- **DMA:** constrains the gatekeepers' own use of advertiser-supplied data. Meta was fined EUR 200m in April 2025 and agreed to a "less personalised ads" option from January 2026.

### Cited Findings
- Google Customer Match, EU consent FAQ:
  - From March 2024, both `ad_user_data` and `ad_personalization` must be GRANTED for EEA users' data to be used in Customer Match.
  - UNSPECIFIED is treated as missing consent; DENIED returns an error.
  - Consent status applies per job, so EEA and non-EEA users or mixed statuses go in separate jobs.
  - After a consent is retracted, previously consented data keeps being used until the list expires or the advertiser removes the user via API.
  - Partners must use Google Ads API v15+ (Consent object). Google now recommends Data Manager / Data Manager API over the Google Ads API for new integrations.
  - For store-sales uploads, consent is evaluated per row.
  - [Google Ads Help, "FAQs About the EU user consent policy for Customer Match upload partners" (no date; accessed 2026-10-27)](https://support.google.com/google-ads/answer/14310715)
- Google EU User Consent Policy:
  - For end users in the EEA, UK and Switzerland, obtain consent for cookies/local storage where legally required, and for "collecting, sharing, and using personal data to personalize ads".
  - Retain consent records and give clear revocation instructions.
  - Clearly identify each party that may collect, receive or use the data, with prominent information about each party's use.
  - Non-compliance may lead to suspension or termination.
  - [Google EU user consent policy (no date shown; accessed 2026-10-27)](https://www.google.com/about/company/user-consent-policy/)
- Braze (partner integration doc): Google rejects EEA users synced without consent fields set to granted, and will not serve ads to them. — [Braze docs (accessed 2026-10-27)](https://braze.com/docs/partners/canvas_steps/google_audience_sync/)
- Meta Custom Audiences Terms (customer list), effective 3 Dec 2025:
  - Data is hashed before upload and deleted after matching, "depending on your choice of optional features" (cl. 5).
  - The advertiser warrants rights, permissions and a legal basis (cl. 1).
  - No information about children under 13 or sensitive categories in audience names or criteria (cl. 2).
  - The advertiser must not use data of people who used its opt-out, and must remove later opt-outs from audiences (cl. 4).
  - Meta will not give other advertisers access, link audiences to user info, or build interest profiles from them without consent (cl. 6).
  - Audiences cannot be sold or shared outside Meta tools (cl. 10).
  - Advertiser is controller and Meta Platforms Ireland is processor for the EU, under the Data Processing Terms (cl. 11).
  - [Meta Custom Audiences Terms](https://www.facebook.com/legal/terms/customaudience)
- History: in 2018 Facebook introduced a "Custom Audiences permission" tool requiring advertisers to certify consent or permission for e-mail/phone lists. — [TechCrunch (13 Jun 2018)](https://techcrunch.com/2018/06/13/facebook-custom-audiences-consent/)
- LinkedIn Matched Audiences:
  - E-mail lists are hashed in the browser before reaching LinkedIn, or can be uploaded as SHA-256 hex.
  - Contact-list data is automatically deleted within 30 days.
  - Audiences unused for 90 days are deleted.
  - [LinkedIn Help, "Data collection and storage for LinkedIn Matched Audiences" (accessed 2026-10-27)](https://www.linkedin.com/help/lms/answer/81195)
- DMA (Regulation (EU) 2022/1925), Art. 5(2)(a): without end-user consent, a gatekeeper shall not process, for online advertising services, personal data of end users using services of third parties that use the gatekeeper's core platform services. — [DMA, EUR-Lex](https://eur-lex.europa.eu/eli/reg/2022/1925/oj)
- Meta and the DMA:
  - The Commission fined Meta EUR 200m in April 2025 over its "pay or consent" model.
  - In Dec 2025 Meta agreed to offer EU users, from January 2026, a choice between full personalisation and a "less personalised" option that shares less data, and kept the paid ad-free tier.
  - The Commission said the case is not closed and it will monitor uptake.
  - [TechRadar (Dec 2025)](https://www.techradar.com/pro/meta-promises-to-reduce-data-sharing-for-eu-users-by-2026-to-avoid-eu-gdpr-fines); [The Current (Dec 2025)](https://www.thecurrent.com/data-privacy-meta-users-option-less-personalized-ads-eu); [heise (Dec 2025)](https://heise.de/-11107480)

### Inferences
- For a Google destination, Padhoc cannot meet Google's rules from an e-mail opt-in alone. It needs a per-row (or per-job) consent state that maps to `ad_user_data` and `ad_personalization`.
  - Only rows with both granted should go to Google for EEA users.
  - Separate jobs per consent status; never send a mixed list under one GRANTED flag.
- Google's mechanism has no "legitimate interest" signal. In practice Customer Match in the EEA is consent-only, whatever the GDPR legitimate-interest debate concludes.
- Google's consent fields were introduced in March 2024, the DMA compliance deadline for gatekeepers. That timing suggests they partly serve DMA Art. 5(2) compliance. This is an inference; the Google FAQ does not mention the DMA.
- Meta's and Google's terms both require the advertiser to keep removing opted-out people from existing audiences. A Padhoc destination needs a "remove" or "replace" delivery path, not just "add".
- A full replace on each approved snapshot is simplest and fits "nothing in storage is overwritten": the platform list is replaced while Padhoc's own snapshots stay immutable.
- Meta's "less personalised ads" option and DMA consent requirements probably reduce how many matched users can be reached. They do not change the advertiser's own GDPR obligations.

### Gaps
- LinkedIn's current EU contractual role (processor vs controller) and any consent attestation for Matched Audiences were not found. Its DPA/Ads Agreement needs a direct read.
- LinkedIn (Microsoft) is also a DMA gatekeeper for online social networking; I did not verify any LinkedIn DMA consent changes for Matched Audiences.
- Whether users who chose Meta's "less personalised ads" option (from Jan 2026) can still be reached via customer-list Custom Audiences was not found.
- I did not re-read the full Google Customer Match policy (first-party data requirements, membership duration).
- Any Meta consent field in the Marketing API for EEA customer-list uploads (an equivalent of Google's) was not found.

## 5. Enforcement and court cases 2022–2026 on custom audiences, customer match or hashed-e-mail matching

### Takeaway
The only on-point fine found is the CNIL's EUR 3.5m decision of 30 Dec 2025 (published 22 Jan 2026): loyalty-list upload to a social network on e-mail/SMS consent, no DPIA, poor notice, adopted together with 16 EU DPAs. The rest of the 2022–2026 landscape is adjacent:
- CJEU rulings on legal basis (Meta v Bundeskartellamt 2023, KNLTB 2024, Inteligo 2025) and on identifiability (IAB Europe 2024, SRB 2025).
- DMA enforcement against Meta (2025).
- German damages suits over Meta's Business Tools / pixel (2025–2026).

The foundational customer-list case (VG Bayreuth / BayLDA) is from 2018. No Dutch decision was found.

### Cited Findings
- CNIL SAN-2025-017 (30 Dec 2025, published 22 Jan 2026): EUR 3.5m.
  - Breaches: Art. 6 (invalid consent for transferring loyalty members' identifiers to a social network); Arts. 12–13; Art. 32 (SHA-256 unsuitable for passwords); Art. 35 (no DPIA despite high volume and data matching); Art. 82 Loi Informatique et Libertés (cookies).
  - More than 10.5m people affected; adopted with 16 counterparts.
  - [CNIL (22 Jan 2026)](https://cnil.fr/fr/transmission-de-donnees-un-reseau-social-des-fins-publicitaires-sanction)
  - Reported by Haerting as Intersport; unconfirmed by the CNIL — [Haerting (2026)](https://haerting.de/en/insights/follow-the-rule-of-law-episode-170/)
- CJEU KNLTB (C-621/22, 4 Oct 2024): reference from the Dutch court in the AP's EUR 525k fine against a sports federation for giving member data to sponsors for marketing. — [CMS (Oct 2024)](https://cms.law/en/nld/legal-updates/european-court-overrules-dutch-data-protection-authority-a-purely-commercial-interest-can-constitute-a-lawful-basis-for-the-processing-of-personal)
- CJEU Inteligo Media (C-654/23, 13 Nov 2025): Romanian DPA fine of EUR 9,000 over newsletters; clarifies the scope of the soft opt-in. — [2B Advice (21 Nov 2025)](https://2b-advice.com/en/2025/11/21/eugh-newsletter-possible-without-consent-these-are-the-conditions/); [Matheson (Nov 2025)](https://www.matheson.com/insights/cjeu-clarifies-direct-marketing-rules-under-eprivacy-directive/)
- CJEU EDPS v SRB (C-413/23 P, 4 Sep 2025): relative concept of pseudonymised data, and the transparency duty about recipients from the controller's perspective. — [EUR-Lex](https://eur-lex.europa.eu/eli/C/2025/5551/oj/eng); [FPF (31 Oct 2025)](https://fpf.org/blog/rethinking-personal-data-the-cjeus-contextual-turn-in-edps-vs-srb/)
- CJEU Meta v Bundeskartellamt (C-252/21, 4 Jul 2023): limits on legitimate interest for personalised advertising. — [William Fry (Jul 2023)](https://www.williamfry.com/knowledge/adtech-update-cjeu-landmark-data-protection-ruling-for-online-and-behavioural-advertising/)
- European Commission DMA decision against Meta (Apr 2025, EUR 200m), and the Dec 2025 commitment to a less-personalised-ads option from Jan 2026. — [TechRadar (Dec 2025)](https://www.techradar.com/pro/meta-promises-to-reduce-data-sharing-for-eu-users-by-2026-to-avoid-eu-gdpr-fines)
- Germany: Art. 82 GDPR damages claims against Meta over Business Tools (pixel/SDK tracking, not customer lists).
  - Secondary summaries report awards from about EUR 500 to EUR 5,000 per claimant in 2025–2026 (e.g. LG Leipzig 4 Jul 2025; OLG München 18 Dec 2025; OLG Stuttgart 29 Apr 2026), with many claims dismissed.
  - Figures from aggregated search summaries; not individually verified.
  - [LG Frankfurt a.M., 26 May 2025, 2-01 O 30/24 (rewis)](https://rewis.io/urteile/urteil/3go-26-05-2025-2-01-o-3024/); [Loschelder newsletter (Mar 2026)](https://loschelder.de/fileadmin/redaktion/newsletter/pdf/datenschutzrecht/2026_03_Maerz_2_Beitrag.pdf); [Otto Schmidt (8 Jul 2025)](https://www.otto-schmidt.de/news/wirtschaftsrecht/immaterieller-schadensersatz-wegen-datenschutzverstossen-von-meta-5-000-entschadigung-fur-facebook-nutzer-2025-07-08.html)
- Foundational pre-2022 case: VG Bayreuth 8 May 2018 (B 1 S 18.105), upheld by the Bavarian VGH. It confirmed the BayLDA ban on customer-list Custom Audiences without consent and the BayLDA view that hashing is not anonymisation. — [IHK Bayreuth](https://www.ihk.de/bayreuth/hauptnavigation/service/recht/datenschutz/facebook-custom-audience-nur-mit-einwilligung-4439738); [Dr. Datenschutz (2018)](https://www.dr-datenschutz.de/vg-bayreuth-bestaetigt-facebook-custom-audiences-ist-rechtswidrig/)

### Inferences
- The CNIL decision is the template for how a DPA will examine a Padhoc "advertising" destination:
  - Was the specific purpose (transfer to the named platform for ads) in the consent wording?
  - Was the information easy to reach?
  - Were purposes mapped to legal bases?
  - Was a DPIA done, given the volume and matching?
- It was adopted jointly with 16 DPAs. The Dutch AP may well have been among them, though the list is not given. That gives it cross-border weight beyond France.
- Exposure for a club or Fanalists comes from two directions: DPA fines (a CNIL-style case) and Art. 82 damages claims, which German courts have recently entertained for Meta-related data flows.

### Gaps
- I found no Dutch AP decision, Dutch court ruling, Spanish/Italian/Irish DPA decision, or BayLDA decision from 2022–2026 specifically on customer-list uploads to ad platforms.
- The list of the 16 co-deciding DPAs in the CNIL case was not found.
- The Irish DPC's Oct 2024 LinkedIn decision on legal basis for behavioural analysis and targeted ads (reported fine EUR 310m) was not verified in this session. Its relevance to Matched Audiences is unclear.
- I did not re-verify CJEU Schrems v Meta (C-446/21, 4 Oct 2024) on data minimisation in ad targeting in this session.

## 6. Practical implications: what a separate "advertising" purpose and view should enforce, and what proof Padhoc should record

### Takeaway
An ad-audience destination should be its own purpose ("advertising" or "ad_audience"), separate from "marketing" (e-mail). Its admin-defined view should select only people with a specific, current ad-platform consent (or, where an admin documents it, a legitimate-interest basis with collection-time notice and no objection). It must apply global suppression for Art. 21 objections, withdrawals, erasures and minors.

Each approved upload should record proof covering:
- the legal basis and wording version per row;
- the platform terms accepted;
- the DPIA or LIA reference;
- the consent fields sent (Google);
- per-member inclusion, through the membership index;
- the propagation of removals.

### Cited Findings
- What regulators and platforms require, which drives the controls:
  - Consent must be specific to the transfer for ad targeting; a purpose-specific tick box is the model; e-mail/SMS opt-in insufficient — [CNIL (22 Jan 2026)](https://cnil.fr/fr/transmission-de-donnees-un-reseau-social-des-fins-publicitaires-sanction)
  - A DPIA is expected for large-scale list matching (Art. 35 breach found) — [CNIL (22 Jan 2026)](https://cnil.fr/fr/transmission-de-donnees-un-reseau-social-des-fins-publicitaires-sanction)
  - For legitimate interest: notice at collection naming social-media advertising, related services only, objection offered at collection; information duties do not count towards the balancing; joint arrangement must bar the platform's incompatible further use — [EDPB Guidelines 8/2020 v2.0 (13 Apr 2021)](https://edpb.europa.eu/system/files/2021-04/edpb_guidelines_082020_on_the_targeting_of_social_media_users_en.pdf)
  - Recipients must be disclosed at collection, judged from the controller's perspective even if the data is pseudonymised for the recipient — [FPF on SRB paras. 102–112 (31 Oct 2025)](https://fpf.org/blog/rethinking-personal-data-the-cjeus-contextual-turn-in-edps-vs-srb/)
  - Google: both consent signals GRANTED per EEA user; separate jobs per consent status; keep consent records; revocation instructions; remove users after retraction — [Google FAQ](https://support.google.com/google-ads/answer/14310715); [Google EU user consent policy](https://www.google.com/about/company/user-consent-policy/)
  - Meta: honour the advertiser's opt-outs before upload and remove later opt-outs; no under-13 or sensitive-category information in audiences; legal-basis warranty — [Meta Custom Audiences Terms (3 Dec 2025)](https://www.facebook.com/legal/terms/customaudience)
  - GDPR Art. 21(2)–(4): absolute right to object to direct marketing including profiling; stop processing; inform explicitly. Art. 7(1): the controller must be able to demonstrate consent. Art. 30: record of processing. Art. 26: joint-controller arrangement whose essence is made available to data subjects — [GDPR, EUR-Lex](https://eur-lex.europa.eu/eli/reg/2016/679/oj)
  - LinkedIn deletes uploaded contact lists within 30 days and unused audiences within 90 days — [LinkedIn Help](https://www.linkedin.com/help/lms/answer/81195)
  - The advertiser should document in advance why it chose a legal basis (Dutch practitioner advice) — [Emerce/DDMA (c. 2020)](https://www.emerce.nl/?p=3134479)

### Inferences
Design recommendations for Padhoc, derived from the findings above (not legal requirements stated by any one source).

**A. Purpose model**
- Add a distinct purpose, e.g. `advertising` (or `ad_audience`), not reusable with `marketing`.
- Ad destinations (Meta, Google, LinkedIn) accept only snapshots made under this purpose, and the `marketing` purpose can never feed an ad destination.
- This mirrors the CNIL's finding that e-mail consent and social-targeting consent are different processing.
- Consider sub-purposes or tags per platform (`advertising:meta`, `advertising:google`), since the CNIL and Google expect each recipient to be named.

**B. What the admin-defined view must contain or enforce** (Padhoc can check this mechanically at view registration and at every snapshot)
- A separate consent column, e.g. `ad_platform_consent` or per platform `consent_meta_ads` / `consent_google_ads`. Never the e-mail opt-in column.
- Consent metadata columns: `consent_given_at`, `consent_text_version` or `notice_version`, `consent_source` (form or channel), `consent_withdrawn_at`.
- For Google, the view should expose both `ad_user_data` and `ad_personalization` states, or one consent that the admin maps explicitly to both.
- Legal basis as a declared attribute of the view. Allowed values:
  - `consent`;
  - `legitimate_interest`, only with a linked LIA document, a notice version that names ad-platform advertising, and a "related offers only" flag.
  - Google destinations should refuse `legitimate_interest`.
- Suppression joins that Padhoc applies as non-removable filters:
  - Art. 21 objection list or global marketing opt-out;
  - consent withdrawals;
  - erasure requests;
  - an "ads opt-out" list.
  - Ideally Padhoc keeps an HMAC-keyed suppression index of its own, so a person who objected stays excluded even if the source view's logic changes.
- Age filter: exclude minors, or at least under-16s. The Netherlands set 16 as the Art. 8 age, and Meta's terms bar under-13 data. Football fan bases include children. (Dutch age threshold from background knowledge, not verified in this session.)
- Geography or residence flag: EEA vs non-EEA rows, because Google consent status applies per job.
- No special-category or sensitive fields in the snapshot or audience name. Only normalised e-mail and phone, optionally country or postcode for match rate. Meta prohibits sensitive information in audience criteria.
- A purpose-relatedness flag: club or own-product offers vs sponsor or third-party offers. Per KNLTB and EDPB Example 2, the latter should require consent.

**C. Delivery behaviour**
- Normalise and hash (SHA-256) before anything leaves. Document it as a security measure, not anonymisation (see Q1).
- Platform-specific consent fields on every Google job; separate jobs per consent status.
- Use full replace (or explicit remove calls) on every approved snapshot, so withdrawals and objections reach audiences already on the platform. Meta's terms and Google's FAQ both require removal.
- Set a maximum audience age or refresh interval. Platforms keep audiences until they expire or are removed.
- Keep "agents never see rows": reports to agents are counts, match-rate distributions and suppression counts only.

**D. Proof to record per approved upload**, in the audit log and membership index
- The snapshot ID, the view definition hash, the purpose, and the declared legal basis.
- The human approver, approval time, and the destination (admin-configured account or ad-account ID).
- Per member, in the membership index, HMAC only, no clear identifiers:
  - included or excluded;
  - consent timestamp and consent-text version at snapshot time;
  - which suppression rule excluded them.
- This enables Art. 7(1) "demonstrate consent", answers to Art. 15 access requests ("was I sent to Meta, when?"), and proof of removal after objection.
- The consent signals sent to Google per job, and the platform API response (accepted or rejected counts).
- The platform terms version accepted: Meta Custom Audience Terms effective date, Google EU User Consent Policy, LinkedIn terms. Plus a pointer to the Art. 26 arrangement or DPA on file.
- References to the DPIA and, if relevant, the LIA (document ID and version). The CNIL fined the absence of a DPIA.
- The privacy-notice version in force, showing the platform named as recipient (SRB transparency point).
- Removal events: when a withdrawal or objection was processed, and when the platform list was replaced or the member removed.
- A retention policy for the audit trail itself. Keep proof for the limitation period, and keep it as non-identifying as possible (HMAC index, no raw e-mails).

**E. Gate before offering ad destinations at all**
Padhoc could make an ad destination unconfigurable until an admin attests to and uploads, or links, the following:
- the DPIA;
- the consent wording or notice naming each platform;
- confirmation that the platform's terms are accepted, with a pointer to the joint-controller arrangement or processor terms;
- the legal-basis choice and its documentation.

Approvals stay human-only, which matches the CNIL's emphasis on accountability.

### Gaps
- No regulator guidance was found that prescribes specific technical records for audience uploads. The proof list above is inferred from GDPR accountability rules, the CNIL decision, the EDPB guidelines and platform terms.
- The Dutch age of digital consent (16, UAVG art. 5) and its application to ad-platform consent were not re-verified in this session.
- Whether Fanalists, the clubs, or both are controllers for fan data (and so who must hold the consent and sign platform terms) depends on their contracts. Not researched here.
- International transfers (Meta, Google and LinkedIn US entities; EU-US Data Privacy Framework status in 2026) were not researched and affect the DPIA.
