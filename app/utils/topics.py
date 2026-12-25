"""
Imole Media House (Ìròyìn Akékàká) — Nigeria-First & Bilingual Yorùbá Desk Section Architecture.

Powers:
1. Clean single-row section sub-navigation bars on /category/<slug> and /topic/<slug>
   (NEVER duplicating the global primary category navbar).
2. Rich, deduplicated BBC-style dropdown topic fronts (/topic/<slug>) for every desk in the
   menu drawer and section sub-nav — full bilingual (English + Yorùbá) labels & descriptions!
3. Dedicated Ìròyìn Yorùbá Desk (/category/yoruba) & Southwest Nigeria (Oyo / Ogbomoso / Ibadan / Osun / Ejigbo)
   sub-topics alongside National Nigerian and International reporting.
"""

from __future__ import annotations

from sqlalchemy import String, cast, or_


# Nigeria-First & Bilingual (English + Yorùbá) Category Blueprint
BBC_EXPANDED_CATEGORIES: list[dict] = [
    {'name': 'News', 'slug': 'news', 'description': 'Breaking Nigerian, Oyo & Osun, and international news dispatches from Imole Media House.', 'color': '#C8102E', 'sort_order': 1},
    {'name': 'Yorùbá', 'slug': 'yoruba', 'description': 'Ìròyìn Akékàká ní èdè Yorùbá — Ògbómọ̀ṣọ́, Ìbàdàn, Èjìgbò, Nàìjíríà àti àgbáyé.', 'color': '#C8102E', 'sort_order': 2},
    {'name': 'Nigeria', 'slug': 'nigeria', 'description': 'Oyo State, Osun State, Lagos, Abuja, and all 36 states across the federation.', 'color': '#0D0D0D', 'sort_order': 3},
    {'name': 'Politics', 'slug': 'politics', 'description': 'Governance, Aso Rock, State Houses, National Assembly, 2027 elections, and diplomacy.', 'color': '#0D0D0D', 'sort_order': 4},
    {'name': 'Business', 'slug': 'business', 'description': 'Nigerian economy, CBN, Naira, markets, agriculture, energy, banking, and enterprise.', 'color': '#0D0D0D', 'sort_order': 5},
    {'name': 'Sports', 'slug': 'sports', 'description': 'Super Eagles, Super Falcons, NPFL, Shooting Stars (3SC), Premier League, and boxing.', 'color': '#0D0D0D', 'sort_order': 6},
    {'name': 'Entertainment', 'slug': 'entertainment', 'description': 'Yorùbá cinema, Nollywood, Afrobeats, Fuji, Gospel music, and celebrity culture.', 'color': '#0D0D0D', 'sort_order': 7},
    {'name': 'World', 'slug': 'world', 'description': 'Major international headlines across Europe, the Americas, Middle East, and Asia.', 'color': '#0D0D0D', 'sort_order': 8},
    {'name': 'Africa', 'slug': 'africa', 'description': 'Pan-African reporting across West, East, North, and Southern Africa.', 'color': '#0D0D0D', 'sort_order': 9},
    {'name': 'Technology', 'slug': 'technology', 'description': 'Artificial intelligence, fintech, telecoms, cybersecurity, and digital innovation.', 'color': '#0D0D0D', 'sort_order': 10},
    {'name': 'Culture', 'slug': 'culture', 'description': 'Yorùbá heritage, royal palaces, arts, faith, books, festivals, and contemporary society.', 'color': '#0D0D0D', 'sort_order': 11},
    {'name': 'Security', 'slug': 'security', 'description': 'Amotekun, national defence, policing, justice, anti-corruption, and community safety.', 'color': '#0D0D0D', 'sort_order': 12},
    {'name': 'Videos', 'slug': 'videos', 'description': 'Imole TV broadcast video reports, eyewitness dispatches, and studio explainers.', 'color': '#0D0D0D', 'sort_order': 13},
    {'name': 'Education', 'slug': 'education', 'description': 'LAUTECH, UI, OAU, Nigerian universities, WAEC, JAMB, scholarships, and reform.', 'color': '#0D0D0D', 'sort_order': 14},
    {'name': 'Health', 'slug': 'health', 'description': 'Public health, medicine, wellness, hospital policy, and community care.', 'color': '#0D0D0D', 'sort_order': 15},
    {'name': 'Earth', 'slug': 'earth', 'description': 'Climate, agriculture, environment, clean energy, and weather reporting.', 'color': '#0D0D0D', 'sort_order': 16},
    {'name': 'Opinion', 'slug': 'opinion', 'description': 'In-depth editorial analysis, columns, features, and sharp Nigerian perspectives.', 'color': '#0D0D0D', 'sort_order': 17},
    {'name': 'Science', 'slug': 'science', 'description': 'Scientific breakthroughs, space, biotech, and university research.', 'color': '#0D0D0D', 'sort_order': 18},
]


# Curated, deduplicated, bilingual Sub-Topics per Parent Section (each links cleanly to /topic/<slug>)
SECTION_SUBTOPICS: dict[str, list[dict]] = {
    'news': [
        {
            'slug': 'breaking-dispatches', 'name': 'Breaking News', 'name_yo': 'Ìròyìn Àkọ́kọ́', 'parent': 'news',
            'desc': 'Urgent high-impact developments as they unfold.',
            'desc_yo': 'Àwọn ìṣẹ̀lẹ̀ pàtàkì bí wọ́n ṣe ń ṣẹlẹ̀ ní kíákíá.',
            'keywords': ['breaking', 'explosion', 'emergency', 'protest', 'collapse', 'crisis', 'attack', 'verdict'],
            'prefer_breaking': True,
        },
        {
            'slug': 'nigeria-news', 'name': 'Nigeria Headlines', 'name_yo': 'Àkọlé Ìròyìn Nàìjíríà', 'parent': 'news',
            'desc': 'Top national stories from Lagos, Abuja, and all 36 states.',
            'desc_yo': 'Ìròyìn pàtàkì láti Èkó, Àbújá àti gbogbo ìpínlẹ̀ mẹ́rìndínlógójì.',
            'keywords': ['nigeria', 'nigerian', 'lagos', 'abuja', 'tinubu', 'federal government', 'kano', 'rivers', 'oyo', 'osun'],
        },
        {
            'slug': 'economy-cost-of-living', 'name': 'Cost of Living', 'name_yo': 'Ìwọ̀n Ìgbésí Ayé', 'parent': 'news',
            'desc': 'Inflation, fuel prices, salaries, naira, and household economics.',
            'desc_yo': 'Owó oúnjẹ, epo rọ̀bì, owó oṣù, náírà àti ìnáwó ilé.',
            'keywords': ['inflation', 'salary', 'naira', 'fuel price', 'minimum wage', 'cost of living', 'food price', 'electricity', 'power grid'],
        },
        {
            'slug': 'courts-and-justice', 'name': 'Courts & Justice', 'name_yo': 'Ilé Ẹjọ́ & Ìdájọ́', 'parent': 'news',
            'desc': 'Supreme Court, Appeal Court, EFCC trials, policing, and rule of law.',
            'desc_yo': 'Ilé Ẹjọ́ Gíga, Kòtẹ́milọ́rùn, EFCC, ọlọ́pàá àti òfin orílẹ̀-èdè.',
            'keywords': ['supreme court', 'appeal court', 'high court', 'judge', 'trial', 'efcc', 'police', 'arrest', 'sentenced', 'fraud'],
        },
        {
            'slug': 'investigative-reports', 'name': 'Special Reports', 'name_yo': 'Ìwádìí Pàtàkì', 'parent': 'news',
            'desc': 'Deep-dive reporting, eyewitness accounts, and verified explainers.',
            'desc_yo': 'Ìwádìí jíjinlẹ̀, àlàyé pípé àti ẹ̀rí ojú-korojú.',
            'keywords': ['investigation', 'exclusive', 'report', 'probe', 'panel', 'audit', 'explainer'],
            'prefer_features': True,
        },
        {
            'slug': 'transport-infrastructure', 'name': 'Roads & Infrastructure', 'name_yo': 'Ọ̀nà & Ìdàgbàsókè', 'parent': 'news',
            'desc': 'Expressways, rail links, aviation, ports, and urban development.',
            'desc_yo': 'Ọ̀nà mọ́tò, ọkọ̀ ojú-irin, pápákọ̀ òfurufú àti iṣẹ́ ìlú.',
            'keywords': ['expressway', 'road', 'railway', 'train', 'airport', 'aviation', 'bridge', 'infrastructure', 'housing'],
        },
    ],
    'yoruba': [
        {
            'slug': 'iroyin-ile-yoruba', 'name': 'Ìròyìn Ilẹ̀ Yorùbá', 'name_yo': 'Ìròyìn Ilẹ̀ Yorùbá', 'parent': 'yoruba',
            'desc': 'Ìròyìn tuntun láti Ọ̀yọ́, Ọ̀ṣun, Èkó, Ògùn, Òndó àti Èkìtì.',
            'desc_yo': 'Ìròyìn tuntun láti Ọ̀yọ́, Ọ̀ṣun, Èkó, Ògùn, Òndó àti Èkìtì.',
            'keywords': ['yorùbá', 'yoruba', 'ọ̀yọ́', 'ìbàdàn', 'ogbomoso', 'ògbómọ̀ṣọ́', 'ọ̀ṣun', 'èjìgbò', 'èkó', 'ìjọba', 'ìpínlẹ̀'],
        },
        {
            'slug': 'iselu-yoruba', 'name': 'Ìṣèlú & Ìjọba', 'name_yo': 'Ìṣèlú & Ìjọba', 'parent': 'yoruba',
            'desc': 'Àlàyé lórí ìṣèlú Nàìjíríà, Ààrẹ, àwọn Gómìnà àti ìdìbò.',
            'desc_yo': 'Àlàyé lórí ìṣèlú Nàìjíríà, Ààrẹ, àwọn Gómìnà àti ìdìbò.',
            'keywords': ['ìṣèlú', 'ààrẹ', 'gómìnà', 'ìjọba', 'ìdìbò', 'iléeṣẹ́', 'tinubu', 'makinde', 'adeleke', 'atiku', 'adc'],
        },
        {
            'slug': 'oro-aje-yoruba', 'name': 'Ọrọ̀ Ajé & Ọjà', 'name_yo': 'Ọrọ̀ Ajé & Ọjà', 'parent': 'yoruba',
            'desc': 'Ọjà, náírà, epo rọ̀bì, iṣẹ́ àgbẹ̀ àti ìṣòwò ní Nàìjíríà.',
            'desc_yo': 'Ọjà, náírà, epo rọ̀bì, iṣẹ́ àgbẹ̀ àti ìṣòwò ní Nàìjíríà.',
            'keywords': ['ọrọ̀ ajé', 'náírà', 'owó', 'ọjà', 'báǹkì', 'epo', 'ìṣòwò', 'cbn'],
        },
        {
            'slug': 'aabo-ile-yoruba', 'name': 'Ààbò & Ìdájọ́', 'name_yo': 'Ààbò & Ìdájọ́', 'parent': 'yoruba',
            'desc': 'Àmọ̀tẹ́kùn, ọlọ́pàá, ilé ẹjọ́ àti ààbò agbègbè ní ilẹ̀ Yorùbá.',
            'desc_yo': 'Àmọ̀tẹ́kùn, ọlọ́pàá, ilé ẹjọ́ àti ààbò agbègbè ní ilẹ̀ Yorùbá.',
            'keywords': ['ààbò', 'ọlọ́pàá', 'àmọ̀tẹ́kùn', 'ilé ẹjọ́', 'ìdájọ́', 'afurasi', 'igboho'],
        },
        {
            'slug': 'ere-idaraya-yoruba', 'name': 'Eré Ìdárayá', 'name_yo': 'Eré Ìdárayá', 'parent': 'yoruba',
            'desc': 'Super Eagles, bọ́ọ̀lù àfẹsẹ̀gbá àti àwọn eré ìdárayá àgbáyé.',
            'desc_yo': 'Super Eagles, bọ́ọ̀lù àfẹsẹ̀gbá àti àwọn eré ìdárayá àgbáyé.',
            'keywords': ['bọ́ọ̀lù', 'eré ìdárayá', 'super eagles', 'olùkọ́ni', 'ìdíje', 'góòlù', 'premier league'],
        },
        {
            'slug': 'asa-ati-igbagbo-yoruba', 'name': 'Àṣà, Ìṣẹ̀dálẹ̀ & Ìgbàgbọ́', 'name_yo': 'Àṣà, Ìṣẹ̀dálẹ̀ & Ìgbàgbọ́', 'parent': 'yoruba',
            'desc': 'Àṣà Yorùbá, ààfin àwọn Ọba, eré onítàn, orin àti ìgbàgbọ́.',
            'desc_yo': 'Àṣà Yorùbá, ààfin àwọn Ọba, eré onítàn, orin àti ìgbàgbọ́.',
            'keywords': ['àṣà', 'ọba', 'ààfin', 'orin', 'fíìmù', 'ìgbàgbọ́', 'ọdún', 'kérésìmesì', 'ìtàn'],
        },
    ],
    'nigeria': [
        {
            'slug': 'oyo-ogbomoso-ibadan', 'name': 'Oyo · Ogbomoso & Ibadan', 'name_yo': 'Ọ̀yọ́ · Ògbómọ̀ṣọ́ & Ìbàdàn', 'parent': 'nigeria',
            'desc': 'Local reporting from Ogbomoso, Ibadan, Oke-Ogun, Oyo town, and Ibarapa.',
            'desc_yo': 'Ìròyìn láti Ògbómọ̀ṣọ́, Ìbàdàn, Òkè-Ògùn, Ọ̀yọ́ àti Ìbàràpá.',
            'keywords': ['oyo', 'ibadan', 'ogbomoso', 'makinde', 'olubadan', 'soun', 'lautech', 'oke-ogun', 'ibarapa', 'igboho'],
        },
        {
            'slug': 'osun-ejigbo', 'name': 'Osun · Ejigbo & Osogbo', 'name_yo': 'Ọ̀ṣun · Èjìgbò & Òṣogbo', 'parent': 'nigeria',
            'desc': 'Community, governance, and breaking news across Ejigbo, Osogbo, Ile-Ife, and Ilesa.',
            'desc_yo': 'Ìròyìn láti Èjìgbò, Òṣogbo, Ilé-Ifẹ̀, Iléṣà àti Ìpínlẹ̀ Ọ̀ṣun.',
            'keywords': ['osun', 'osogbo', 'ejigbo', 'adeleke', 'ife', 'ooni', 'ilesa', 'ede', 'iwo'],
        },
        {
            'slug': 'lagos-southwest', 'name': 'Lagos & Southwest', 'name_yo': 'Èkó & Ìwọ̀-Oòrùn Gúúsù', 'parent': 'nigeria',
            'desc': 'Lagos, Ogun, Ondo, Ekiti, and Southwest regional affairs.',
            'desc_yo': 'Èkó, Ògùn, Òndó, Èkìtì àti ìdàgbàsókè agbègbè Ìwọ̀-Oòrùn Gúúsù.',
            'keywords': ['lagos', 'ogun', 'ondo', 'ekiti', 'abeokuta', 'akure', 'ado-ekiti', 'sanwo-olu', 'southwest'],
        },
        {
            'slug': 'abuja-federal', 'name': 'Abuja & Federal', 'name_yo': 'Àbújá & Ìjọba Àpapọ̀', 'parent': 'nigeria',
            'desc': 'Aso Rock, Federal Ministries, National Assembly, and Abuja FCT.',
            'desc_yo': 'Aso Rock, àwọn ilé-iṣẹ́ ìjọba àpapọ̀, Ilé Aṣòfin àti Àbújá.',
            'keywords': ['abuja', 'fct', 'tinubu', 'aso rock', 'federal government', 'minister', 'senate', 'reps'],
        },
        {
            'slug': 'north-east-south-nigeria', 'name': 'North, East & South-South', 'name_yo': 'Àríwá, Ìlà-Oòrùn & Gúúsù', 'parent': 'nigeria',
            'desc': 'Kano, Kaduna, Benue, Rivers, Enugu, Anambra, Delta, and nationwide dispatches.',
            'desc_yo': 'Kánò, Kàdúná, Benue, Rivers, Enugu, Anambra, Delta àti ìpínlẹ̀ mìíràn.',
            'keywords': ['kano', 'kaduna', 'benue', 'rivers', 'enugu', 'anambra', 'delta', 'port harcourt', 'borno', 'katsina'],
        },
        {
            'slug': 'local-government-grassroots', 'name': 'Local Government & Grassroots', 'name_yo': 'Ìjọba Ìbílẹ̀ & Agbègbè', 'parent': 'nigeria',
            'desc': 'LG autonomy, council chairmen, community development, and civic voices.',
            'desc_yo': 'Òmìnira ìjọba ìbílẹ̀, àwọn alága ìjọba ìbílẹ̀ àti ìdàgbàsókè abúlé.',
            'keywords': ['local government', 'lg autonomy', 'council', 'grassroots', 'community', 'ward', 'chairman'],
        },
    ],
    'politics': [
        {
            'slug': 'presidency-aso-rock', 'name': 'Presidency & Aso Rock', 'name_yo': 'Ààrẹ & Aso Rock', 'parent': 'politics',
            'desc': 'Presidential directives, cabinet decisions, and federal policy.',
            'desc_yo': 'Àṣẹ Ààrẹ, ìpinnu ìgbìmọ̀ mínísítà àti ètò ìjọba àpapọ̀.',
            'keywords': ['tinubu', 'presidency', 'aso rock', 'federal executive', 'minister', 'shettima', 'president'],
        },
        {
            'slug': '2027-elections-inec', 'name': '2027 Elections & INEC', 'name_yo': 'Ìdìbò 2027 & INEC', 'parent': 'politics',
            'desc': 'Road to 2027, INEC updates, party primaries, and campaign moves.',
            'desc_yo': 'Ìmúrasílẹ̀ 2027, àjọ INEC, ìbò abẹ́lé àti ìpolongo ìdìbò.',
            'keywords': ['2027', 'election', 'inec', 'voter', 'ballot', 'campaign', 'atiku', 'peter obi', 'primaries'],
        },
        {
            'slug': 'state-governors', 'name': 'State Governors', 'name_yo': 'Àwọn Gómìnà Ìpínlẹ̀', 'parent': 'politics',
            'desc': 'Governance, budgets, and politics across Oyo, Osun, and all 36 states.',
            'desc_yo': 'Ìṣàkóso, ìṣúná owó àti òṣèlú ní Ọ̀yọ́, Ọ̀ṣun àti gbogbo ìpínlẹ̀.',
            'keywords': ['governor', 'makinde', 'adeleke', 'sanwo-olu', 'state government', 'oyo state', 'osun state', 'lagos state'],
        },
        {
            'slug': 'national-assembly', 'name': 'National Assembly', 'name_yo': 'Ilé Ìgbìmọ̀ Aṣòfin', 'parent': 'politics',
            'desc': 'Senate and House of Representatives bills, hearings, and debates.',
            'desc_yo': 'Àbá òfin, ìjíròrò Ilé Ìgbìmọ̀ Aṣòfin Àgbà àti Aṣojú.',
            'keywords': ['senate', 'senator', 'lawmaker', 'house of representatives', 'national assembly', 'legislation'],
        },
        {
            'slug': 'political-parties', 'name': 'Political Parties & Coalitions', 'name_yo': 'Àwọn Ẹgbẹ́ Òṣèlú', 'parent': 'politics',
            'desc': 'APC, PDP, ADC, Labour Party, coalitions, and defections.',
            'desc_yo': 'APC, PDP, ADC, Labour Party, ìṣọ̀kan àti ìyípadà ẹgbẹ́.',
            'keywords': [' apc ', ' pdp ', ' adc ', 'labour party', 'coalition', 'opposition', 'defection'],
        },
        {
            'slug': 'foreign-policy', 'name': 'Foreign Policy & ECOWAS', 'name_yo': 'Ìbáṣepọ̀ Àgbáyé & ECOWAS', 'parent': 'politics',
            'desc': 'Diplomacy, ECOWAS, African Union, and UN summits.',
            'desc_yo': 'Ìbáṣepọ̀ orílẹ̀-èdè, ECOWAS, AU àti àpérò UN.',
            'keywords': ['foreign minister', 'diplomat', 'embassy', 'summit', 'ecowas', 'united nations', 'treaty'],
        },
    ],
    'business': [
        {
            'slug': 'nigerian-economy-cbn', 'name': 'Nigerian Economy & CBN', 'name_yo': 'Ọrọ̀ Ajé Nàìjíríà & CBN', 'parent': 'business',
            'desc': 'Central Bank of Nigeria policy, naira, GDP, and fiscal reforms.',
            'desc_yo': 'Ìlànà Báǹkì Àpapọ̀ CBN, náírà, GDP àti àtúnṣe ọrọ̀ ajé.',
            'keywords': ['cbn', 'central bank', 'naira', 'economy', 'faac', 'revenue', 'inflation', 'gdp', 'interest rate', 'forex'],
        },
        {
            'slug': 'energy-oil-gas', 'name': 'Energy, Oil & Gas', 'name_yo': 'Agbára, Epo & Gáàsì', 'parent': 'business',
            'desc': 'NNPC, Dangote Refinery, OPEC, crude oil, power grid, and gas.',
            'desc_yo': 'NNPC, Ilé-ìfọpo Dangote, OPEC, epo rọ̀bì àti iná mànàmáná.',
            'keywords': ['crude oil', 'natural gas', 'nnpc', 'dangote', 'refinery', 'opec', 'petrol', 'fuel', 'power grid', 'electricity'],
        },
        {
            'slug': 'banking-fintech', 'name': 'Banking & Fintech', 'name_yo': 'Báǹkì & Owó Ìgbàlódé', 'parent': 'business',
            'desc': 'Nigerian banks, fintechs, digital payments, and lending.',
            'desc_yo': 'Àwọn báǹkì Nàìjíríà, fintech, ìsanwó orí ayélujára àti àwìn.',
            'keywords': ['banking', 'commercial bank', 'central bank', 'fintech', 'deposit', 'payment', 'loan', 'credit', 'cbn'],
        },
        {
            'slug': 'agriculture-agribusiness', 'name': 'Agriculture & Markets', 'name_yo': 'Iṣẹ́ Àgbẹ̀ & Ọjà Oúnjẹ', 'parent': 'business',
            'desc': 'Food production, cocoa, cassava, Oyo/Osun farm hubs, and commodity markets.',
            'desc_yo': 'Iṣẹ́ àgbẹ̀, kòkó, ẹ̀gẹ́, oko ní Ọ̀yọ́/Ọ̀ṣun àti ọjà oúnjẹ.',
            'keywords': ['agriculture', 'farmer', 'cocoa', 'food', 'harvest', 'agribusiness', 'cassava', 'grain', 'market'],
        },
        {
            'slug': 'global-markets', 'name': 'Global Markets & Trade', 'name_yo': 'Ọjà Àgbáyé & Ìṣòwò', 'parent': 'business',
            'desc': 'Global stocks, tariffs, commodities, and international finance.',
            'desc_yo': 'Ọjà ìpín àgbáyé, owó dọ́là àti ìṣòwò àgbáyé.',
            'keywords': ['market', 'stock', 'shares', 'wall street', 'earnings', 'tariff', 'investor', 'dollar'],
        },
        {
            'slug': 'work-personal-finance', 'name': 'Work, Tax & Personal Finance', 'name_yo': 'Iṣẹ́, Owó-Orí & Ìṣúná', 'parent': 'business',
            'desc': 'Salaries, taxes, pensions, jobs, SMEs, and everyday financial decisions.',
            'desc_yo': 'Owó-oṣù, owó-orí, owó ìfẹ̀yìntì, iṣẹ́ àti ìṣòwò kékeré.',
            'keywords': ['salary', 'worker', 'tax reform', 'pension', 'employment', 'jobs', 'sme', 'household', 'cost of living'],
        },
    ],
    'sports': [
        {
            'slug': 'nigerian-football', 'name': 'Super Eagles & NPFL', 'name_yo': 'Super Eagles & NPFL', 'parent': 'sports',
            'desc': 'Super Eagles, Super Falcons, NPFL, Shooting Stars (3SC), and NFF.',
            'desc_yo': 'Super Eagles, Super Falcons, NPFL, Shooting Stars (3SC) àti NFF.',
            'keywords': ['super eagles', 'nff', 'npfl', '3sc', 'shooting stars', 'osimhen', 'lookman', 'afcon', 'super falcons'],
        },
        {
            'slug': 'premier-league', 'name': 'Premier League', 'name_yo': 'Premier League', 'parent': 'sports',
            'desc': 'Arsenal, Liverpool, Chelsea, Man City, Man Utd, and English football.',
            'desc_yo': 'Arsenal, Liverpool, Chelsea, Man City, Man Utd àti bọ́ọ̀lù Gẹ̀ẹ́sì.',
            'keywords': ['premier league', 'arsenal', 'liverpool', 'chelsea', 'manchester', 'tottenham', 'football'],
        },
        {
            'slug': 'champions-league-europe', 'name': 'European Football', 'name_yo': 'Bọ́ọ̀lù Yúróòpù', 'parent': 'sports',
            'desc': 'UEFA Champions League, La Liga, Serie A, and continental transfers.',
            'desc_yo': 'Champions League, La Liga, Serie A àti ìràdà agbábọ́ọ̀lù.',
            'keywords': ['champions league', 'real madrid', 'barcelona', 'bayern', 'serie a', 'la liga', 'uefa'],
        },
        {
            'slug': 'boxing-athletics', 'name': 'Boxing, Athletics & NBA', 'name_yo': 'Ẹ̀ṣẹ́, Eré-Sísá & NBA', 'parent': 'sports',
            'desc': 'Heavyweight boxing, Olympics, track & field, tennis, and NBA.',
            'desc_yo': 'Ìjà ẹ̀ṣẹ́, Olympics, eré-sísá, tẹ́nìsì àti bọ́ọ̀lù alápẹ̀rẹ̀.',
            'keywords': ['boxing', 'heavyweight', 'olympic', 'athletics', 'nba', 'basketball', 'tennis', 'world cup'],
        },
        {
            'slug': 'african-sports-afcon', 'name': 'CAF & African Sports', 'name_yo': 'CAF & Eré Áfíríkà', 'parent': 'sports',
            'desc': 'AFCON, CAF Champions League, African qualifiers, and continental athletes.',
            'desc_yo': 'AFCON, CAF Champions League àti àwọn eléré-ìdárayá Áfíríkà.',
            'keywords': ['caf', 'afcon', 'african cup', 'qualifier', 'tobi amusan', 'athletics'],
        },
    ],
    'entertainment': [
        {
            'slug': 'afrobeats-music', 'name': 'Afrobeats, Fuji & Gospel', 'name_yo': 'Afrobeats, Fújì & Orin Ìyìn', 'parent': 'entertainment',
            'desc': 'Afrobeats, Fuji, Gospel, global tours, albums, and awards.',
            'desc_yo': 'Afrobeats, Fújì, orin ìyìn, àwo-orin àti àmì-ẹ̀yẹ orin.',
            'keywords': ['music', 'afrobeats', 'fuji', 'gospel', 'burna', 'wizkid', 'davido', 'asake', 'album', 'concert', 'singer'],
        },
        {
            'slug': 'nollywood-film', 'name': 'Yorùbá Cinema & Nollywood', 'name_yo': 'Fíìmù Yorùbá & Nollywood', 'parent': 'entertainment',
            'desc': 'Yorùbá blockbusters, Nollywood, Netflix, cinema, and filmmakers.',
            'desc_yo': 'Fíìmù Yorùbá, Nollywood, sinimá, Netflix àti àwọn òṣèré.',
            'keywords': ['nollywood', 'yoruba movie', 'film', 'movie', 'cinema', 'actor', 'actress', 'netflix', 'box office'],
        },
        {
            'slug': 'celebrity-lifestyle', 'name': 'Celebrity & Pop Culture', 'name_yo': 'Àwọn Ìlúmọ̀ọ́ká & Àṣà', 'parent': 'entertainment',
            'desc': 'Broadcasting, pop culture, festivals, weddings, and trending stories.',
            'desc_yo': 'Àwọn ìlúmọ̀ọ́ká, ayẹyẹ, tẹlifíṣọ̀n àti ìròyìn tó ń gbòde.',
            'keywords': ['celebrity', 'award', 'festival', 'television', 'viral', 'wedding', 'entertainment'],
        },
        {
            'slug': 'radio-tv-comedy', 'name': 'Comedy, Radio & Creators', 'name_yo': 'Àwàdà, Rédíò & Àwọn Olùṣẹ̀dá', 'parent': 'entertainment',
            'desc': 'Stand-up comedy, skits, podcasts, YouTube, and TikTok creators.',
            'desc_yo': 'Eré àwàdà, pọ́dkáàsì, YouTube, TikTok àti rédíò.',
            'keywords': ['comedy', 'comedian', 'skit', 'podcast', 'creator', 'youtube', 'tiktok', 'radio'],
        },
    ],
    'world': [
        {
            'slug': 'uk-and-europe', 'name': 'UK & Europe', 'name_yo': 'Gẹ̀ẹ́sì & Yúróòpù', 'parent': 'world',
            'desc': 'Britain, Nigerian diaspora in the UK, EU politics, and Europe.',
            'desc_yo': 'Ilẹ̀ Gẹ̀ẹ́sì, àwọn ọmọ Nàìjíríà lókè-òkun àti Yúróòpù.',
            'keywords': ['britain', 'british', 'london', 'uk', 'europe', 'netherlands', 'ukraine', 'russia', 'france', 'germany'],
        },
        {
            'slug': 'us-and-canada', 'name': 'US & Canada', 'name_yo': 'Amẹ́ríkà & Kánádà', 'parent': 'world',
            'desc': 'White House, US Congress, immigration, diaspora affairs, and North America.',
            'desc_yo': 'White House, Ilé Aṣòfin Amẹ́ríkà, ìrìnàjò àti Kánádà.',
            'keywords': ['united states', 'trump', 'washington', 'american', 'white house', 'congress', 'canada'],
        },
        {
            'slug': 'middle-east', 'name': 'Middle East', 'name_yo': 'Àárín Gbùngbùn Ìlà-Oòrùn', 'parent': 'world',
            'desc': 'Israel, Gaza, Iran, Gulf states, and regional diplomacy.',
            'desc_yo': 'Ísírẹ́lì, Gásà, Íránì, àwọn orílẹ̀-èdè Gulf àti àlàáfíà.',
            'keywords': ['israel', 'gaza', 'iran', 'middle east', 'saudi', 'syria', 'lebanon', 'ceasefire'],
        },
        {
            'slug': 'asia-pacific', 'name': 'Asia-Pacific', 'name_yo': 'Éṣíà & Pàsífíìkì', 'parent': 'world',
            'desc': 'China, India, Japan, South Korea, and Indo-Pacific affairs.',
            'desc_yo': 'Ṣáínà, Íńdíà, Jàpáànù, Kòríà àti àgbègbè Éṣíà.',
            'keywords': ['china', 'india', 'japan', 'korea', 'taiwan', 'asia', 'australia'],
        },
        {
            'slug': 'nigerian-diaspora', 'name': 'Diaspora & Migration', 'name_yo': 'Àwọn Ọmọ Nàìjíríà Lókè-Òkun', 'parent': 'world',
            'desc': 'Visas, Japa trends, remittances, embassies, and Nigerians abroad.',
            'desc_yo': 'Físà, ìrìnàjò òkè-òkun, ìfowóránṣẹ́ àti àṣeyọrí ọmọ Nàìjíríà.',
            'keywords': ['diaspora', 'visa', 'immigration', 'embassy', 'remittance', 'passport', 'abroad', 'japa'],
        },
    ],
    'africa': [
        {
            'slug': 'west-africa-ecowas', 'name': 'West Africa & ECOWAS', 'name_yo': 'Ìwọ̀-Oòrùn Áfíríkà & ECOWAS', 'parent': 'africa',
            'desc': 'Nigeria, Ghana, Benin, Senegal, Sahel states, and ECOWAS.',
            'desc_yo': 'Nàìjíríà, Gánà, Bẹ̀nẹ̀, Sẹ́nẹ́gàl, Sahel àti àjọ ECOWAS.',
            'keywords': ['ghana', 'ecowas', 'benin', 'senegal', 'niger', 'mali', 'west africa', 'cameroon', 'nigeria'],
        },
        {
            'slug': 'east-africa', 'name': 'East Africa', 'name_yo': 'Ìlà-Oòrùn Áfíríkà', 'parent': 'africa',
            'desc': 'Kenya, Uganda, Tanzania, Ethiopia, Rwanda, and Horn of Africa.',
            'desc_yo': 'Kẹ́ńyà, Ùgáńdà, Tàǹsáníà, Etìópíà àti Rùwáńdà.',
            'keywords': ['kenya', 'uganda', 'tanzania', 'ethiopia', 'rwanda', 'somalia', 'sudan', 'east africa'],
        },
        {
            'slug': 'southern-africa', 'name': 'Southern Africa', 'name_yo': 'Gúúsù Áfíríkà', 'parent': 'africa',
            'desc': 'South Africa, Zimbabwe, Zambia, Botswana, and SADC developments.',
            'desc_yo': 'Gúúsù Áfíríkà, Sìmbábúwè, Sámbíà àti àjọ SADC.',
            'keywords': ['south africa', 'zimbabwe', 'zambia', 'botswana', 'angola', 'drc', 'congo'],
        },
        {
            'slug': 'north-africa', 'name': 'North Africa', 'name_yo': 'Àríwá Áfíríkà', 'parent': 'africa',
            'desc': 'Egypt, Morocco, Algeria, Tunisia, Libya, and Mediterranean trade.',
            'desc_yo': 'Íjíbítì, Mòrókò, Àljíríà, Tùnísíà àti Líbíà.',
            'keywords': ['egypt', 'morocco', 'algeria', 'tunisia', 'libya', 'cairo', 'north africa'],
        },
        {
            'slug': 'african-economy', 'name': 'African Economy & Trade', 'name_yo': 'Ọrọ̀ Ajé & Ìṣòwò Áfíríkà', 'parent': 'africa',
            'desc': 'AfCFTA trade, AfDB, infrastructure, currencies, and continental investment.',
            'desc_yo': 'Ìṣòwò AfCFTA, AfDB, ìdàgbàsókè àti ìdókòwò ní Áfíríkà.',
            'keywords': ['african economy', 'afcfta', 'afdb', 'mining', 'naira', 'crude oil', 'investment'],
        },
    ],
    'technology': [
        {
            'slug': 'ai-and-future-tech', 'name': 'AI & Future Tech', 'name_yo': 'Ọgbọ́n Àtọwọ́dá (AI)', 'parent': 'technology',
            'desc': 'Artificial intelligence models, regulation, robotics, and smart devices.',
            'desc_yo': 'Ọgbọ́n àtọwọ́dá AI, àwọn ohun èlò ìgbàlódé àti òfin ìmọ̀ ẹ̀rọ.',
            'keywords': ['artificial intelligence', ' ai ', 'openai', 'chatgpt', 'claude', 'nvidia', 'meta', 'smart glasses', 'robotics'],
        },
        {
            'slug': 'startups-and-fintech', 'name': 'Nigerian Tech & Fintech', 'name_yo': 'Fintech & Ìṣòwò Ẹ̀rọ', 'parent': 'technology',
            'desc': 'Lagos startups, African fintech, digital payments, and venture funding.',
            'desc_yo': 'Àwọn ilé-iṣẹ́ ìmọ̀ ẹ̀rọ Èkó, fintech àti ìsanwó ayélujára.',
            'keywords': ['startup', 'fintech', 'crypto', 'digital payment', 'paystack', 'flutterwave', 'opay', 'moniepoint'],
        },
        {
            'slug': 'telecoms-mobile', 'name': 'Telecoms, 5G & Mobile', 'name_yo': 'Ìbánisọ̀rọ̀, 5G & Fóònù', 'parent': 'technology',
            'desc': 'MTN, Airtel, Glo, 5G networks, Starlink, and smartphones.',
            'desc_yo': 'MTN, Airtel, Glo, 5G, Starlink àti àwọn fóònù ìgbàlódé.',
            'keywords': ['telecom', 'airtel', 'mtn', 'glo', 'ncc', '5g', 'smartphone', 'starlink', 'broadband'],
        },
        {
            'slug': 'cybersecurity', 'name': 'Cybersecurity & Privacy', 'name_yo': 'Ààbò Ayélujára & Àṣírí', 'parent': 'technology',
            'desc': 'Privacy bans, data breaches, cyber-attacks, and online safety.',
            'desc_yo': 'Ààbò ìsọfúnni, ìdènà olè ayélujára àti àṣírí aráàlú.',
            'keywords': ['cyber', 'privacy', 'hacker', 'data breach', 'ransomware', 'phishing', 'online safety'],
        },
    ],
    'culture': [
        {
            'slug': 'yoruba-heritage-palaces', 'name': 'Yorùbá Heritage & Palaces', 'name_yo': 'Àṣà Yorùbá & Ààfin Ọba', 'parent': 'culture',
            'desc': 'Royal institutions, Ooni, Alaafin, Soun, Olubadan, and traditional festivals.',
            'desc_yo': 'Àwọn Ọba Aládé — Ọọ̀ni, Aláàfin, Ṣọ̀ún, Olúbàdàn àti ọdún ìbílẹ̀.',
            'keywords': ['yoruba', 'ooni', 'alaafin', 'soun', 'olubadan', 'palace', 'heritage', 'festival', 'tradition', 'culture'],
        },
        {
            'slug': 'faith-and-community', 'name': 'Faith & Community', 'name_yo': 'Ìgbàgbọ́ & Agbègbè', 'parent': 'culture',
            'desc': 'Churches, mosques, faith leaders, Christmas/Eid traditions, and civic life.',
            'desc_yo': 'Ìjọ, mọ́ṣálásí, àwọn aṣáájú ẹ̀sìn, ọdún Kérésìmesì, Ìlẹ́yá àti àwùjọ.',
            'keywords': ['church', 'mosque', 'cleric', 'pastor', 'imam', 'faith', 'christmas', 'kérésìmesì', 'community', 'christian', 'muslim'],
        },
        {
            'slug': 'arts-and-books', 'name': 'Arts, Books & History', 'name_yo': 'Ọ̀nà, Ìwé & Ìtàn', 'parent': 'culture',
            'desc': 'Literature, theatre, visual art, museums, and Nigerian history.',
            'desc_yo': 'Ìwé kíkọ, eré orí ìtàgé, àwòrán àti ìtàn ilẹ̀ wa.',
            'keywords': ['book', 'author', 'theatre', 'visual art', 'museum', 'history', 'society'],
        },
        {
            'slug': 'food-fashion-lifestyle', 'name': 'Food, Fashion & Aso-Oke', 'name_yo': 'Oúnjẹ, Aṣọ-Òkè & Ìgbésí Ayé', 'parent': 'culture',
            'desc': 'Nigerian cuisine, Aso-Oke weaving, Adire, fashion, and modern living.',
            'desc_yo': 'Oúnjẹ ìbílẹ̀, aṣọ-òkè, àdìrẹ, oge àti ìgbésí ayé.',
            'keywords': ['food', 'fashion', 'aso-oke', 'adire', 'cuisine', 'design', 'lifestyle', 'travel'],
        },
    ],
    'security': [
        {
            'slug': 'amotekun-community-safety', 'name': 'Amotekun & Community Safety', 'name_yo': 'Àmọ̀tẹ́kùn & Ààbò Ìlú', 'parent': 'security',
            'desc': 'Southwest security network, vigilantes, local policing, and safety alerts.',
            'desc_yo': 'Àjọ Àmọ̀tẹ́kùn, ọlọ́pàá agbègbè àti ààbò ẹ̀mí àti dúkìá.',
            'keywords': ['amotekun', 'vigilante', 'police', 'oyo police', 'osun police', 'arrest', 'suspect', 'kidnap', 'community safety'],
        },
        {
            'slug': 'defence-military', 'name': 'Defence, Military & NSCDC', 'name_yo': 'Ológun & NSCDC', 'parent': 'security',
            'desc': 'Nigerian Armed Forces, NSCDC, defence operations, and national security.',
            'desc_yo': 'Àwọn ológun Nàìjíríà, NSCDC àti iṣẹ́ ààbò orílẹ̀-èdè.',
            'keywords': ['military', 'army', 'soldier', 'defence', 'nscdc', 'troops', 'bandit', 'herders', 'security forces'],
        },
        {
            'slug': 'anti-corruption-efcc', 'name': 'Anti-Corruption & EFCC', 'name_yo': 'Ìjàkadì Ìwà Ìbàjẹ́ & EFCC', 'parent': 'security',
            'desc': 'EFCC, ICPC, financial crimes, extortion crackdowns, and accountability.',
            'desc_yo': 'EFCC, ICPC, ìfipámúni-sanwó àti ìdájọ́ ìwà ìbàjẹ́.',
            'keywords': ['efcc', 'icpc', 'fraud', 'extortion', 'corruption', 'money laundering', 'prosecution'],
        },
        {
            'slug': 'policing-crime-watch', 'name': 'Police & Crime Desk', 'name_yo': 'Ọlọ́pàá & Ìwà Ọ̀daràn', 'parent': 'security',
            'desc': 'Police summons, investigations, arrests, and state command briefings.',
            'desc_yo': 'Ìpè ọlọ́pàá, ìwádìí ọ̀daràn àti ìròyìn láti ilé-iṣẹ́ ọlọ́pàá.',
            'keywords': ['police', 'summon', 'arrests', 'command', 'crime', 'investigation', 'suspect'],
        },
    ],
    'education': [
        {
            'slug': 'universities-asuu', 'name': 'Universities (LAUTECH, UI, OAU)', 'name_yo': 'Yunifásítì (LAUTECH, UI, OAU)', 'parent': 'education',
            'desc': 'Nigerian universities, polytechnics, ASUU, TETFUND, and campus policy.',
            'desc_yo': 'LAUTECH, UI, OAU, ASUU, TETFUND àti ìròyìn ilé-ẹ̀kọ́ gíga.',
            'keywords': ['lautech', 'university of ibadan', 'oau', 'university', 'asuu', 'polytechnic', 'student', 'tetfund'],
        },
        {
            'slug': 'waec-jamb-exams', 'name': 'WAEC, JAMB & Schools', 'name_yo': 'WAEC, JAMB & Ilé-Ìwé', 'parent': 'education',
            'desc': 'National exams, curriculum updates, teachers, and secondary schools.',
            'desc_yo': 'Ìdánwò WAEC, JAMB, NECO, àwọn olùkọ́ àti ilé-ìwé.',
            'keywords': ['waec', 'jamb', 'neco', 'exam', 'school', 'teacher', 'education'],
        },
        {
            'slug': 'scholarships-skills', 'name': 'Scholarships & Youth Skills', 'name_yo': 'Ìrànlọ́wọ́ Ẹ̀kọ́ & Ọ̀dọ́', 'parent': 'education',
            'desc': 'Scholarships, student loans (NELFUND), bursaries, and digital skills.',
            'desc_yo': 'Ìrànlọ́wọ́ owó ilé-ìwé, NELFUND àti ìdánilẹ́kọ̀ọ́ ọ̀dọ́.',
            'keywords': ['scholarship', 'bursary', 'nelfund', 'fellowship', 'grant', 'training', 'youth'],
        },
        {
            'slug': 'yoruba-language-studies', 'name': 'Yorùbá Language & Learning', 'name_yo': 'Èdè Yorùbá & Ìmọ̀', 'parent': 'education',
            'desc': 'Promoting Yorùbá literacy, mother-tongue education, and cultural studies.',
            'desc_yo': 'Ìgbélárugẹ èdè Yorùbá, ẹ̀kọ́ èdè abínibí àti ìwádìí.',
            'keywords': ['yoruba', 'language', 'literacy', 'curriculum', 'mother tongue', 'books'],
        },
    ],
    'health': [
        {
            'slug': 'public-health', 'name': 'Hospitals & Public Health', 'name_yo': 'Ilé Ìwòsàn & Ìlera Aráàlú', 'parent': 'health',
            'desc': 'UCH Ibadan, teaching hospitals, vaccines, NAFDAC, and health policy.',
            'desc_yo': 'UCH Ìbàdàn, ilé ìwòsàn, abẹ́rẹ́ àjẹsára àti NAFDAC.',
            'keywords': ['health', 'hospital', 'uch', 'doctor', 'medical', 'vaccine', 'disease', 'nafdac'],
        },
        {
            'slug': 'wellness-mental-health', 'name': 'Wellness & Mental Health', 'name_yo': 'Ìlera Ọpọlọ & Ìtọ́jú Ara', 'parent': 'health',
            'desc': 'Nutrition, maternal care, mental wellbeing, and preventive medicine.',
            'desc_yo': 'Oúnjẹ aṣaralóore, ìtọ́jú aboyún àti ìlera ọpọlọ.',
            'keywords': ['mental health', 'nutrition', 'wellness', 'maternal', 'fitness', 'therapy'],
        },
        {
            'slug': 'drugs-food-safety', 'name': 'Medicine & Food Safety', 'name_yo': 'Ààbò Oògùn & Oúnjẹ', 'parent': 'health',
            'desc': 'NAFDAC alerts, pharmaceutical regulation, and safe consumer goods.',
            'desc_yo': 'Ìkìlọ̀ NAFDAC, òògùn tó péye àti ààbò oúnjẹ.',
            'keywords': ['nafdac', 'drug', 'pharmacy', 'food safety', 'medicine', 'recall'],
        },
        {
            'slug': 'global-health-outbreaks', 'name': 'Global Health & WHO', 'name_yo': 'Ìlera Àgbáyé & WHO', 'parent': 'health',
            'desc': 'WHO advisories, NCDC updates, epidemic readiness, and global medicine.',
            'desc_yo': 'Ìtọ́sọ́nà WHO, NCDC àti ìdènà àrùn káríayé.',
            'keywords': ['who', 'ncdc', 'outbreak', 'virus', 'malaria', 'cholera', 'clinic'],
        },
    ],
    'earth': [
        {
            'slug': 'climate-and-weather', 'name': 'NiMet Weather & Floods', 'name_yo': 'Ojú Ọjọ́ NiMet & Ìkún-Omi', 'parent': 'earth',
            'desc': 'NiMet forecasts, floods, rainfall, heatwaves, and seasonal alerts.',
            'desc_yo': 'Àsọtẹ́lẹ̀ ojú-ọjọ́ NiMet, òjò, ìkún-omi àti ooru.',
            'keywords': ['nimet', 'climate', 'weather', 'flood', 'rainfall', 'storm', 'environment'],
        },
        {
            'slug': 'clean-energy', 'name': 'Solar, CNG & Clean Energy', 'name_yo': 'Iná Oòrùn, CNG & Agbára', 'parent': 'earth',
            'desc': 'Solar mini-grids, CNG vehicles, power transition, and renewables.',
            'desc_yo': 'Agbára oòrùn, ọkọ̀ CNG àti agbára tuntun.',
            'keywords': ['solar', 'renewable', 'clean energy', 'power grid', 'cng', 'battery'],
        },
        {
            'slug': 'farming-food-security', 'name': 'Farming & Food Security', 'name_yo': 'Oko & Ààbò Oúnjẹ', 'parent': 'earth',
            'desc': 'Climate-smart farming, soil care, water, and rural sustainability.',
            'desc_yo': 'Iṣẹ́ àgbẹ̀ ìgbàlódé, ilẹ̀ oko àti oúnjẹ tó pọ̀.',
            'keywords': ['farm', 'agriculture', 'harvest', 'drought', 'water', 'forest', 'food security'],
        },
        {
            'slug': 'wildlife-conservation', 'name': 'Nature & Conservation', 'name_yo': 'Ìdáàbòbò Ẹ̀dá & Igbó', 'parent': 'earth',
            'desc': 'Forest reserves, wildlife protection, rivers, and urban sanitation.',
            'desc_yo': 'Igbó ìdáàbòbò, odò, ẹranko àti ìmọ́tótó àyíká.',
            'keywords': ['wildlife', 'forest', 'conservation', 'ocean', 'river', 'pollution', 'recycling'],
        },
    ],
    'opinion': [
        {
            'slug': 'analysis-and-commentary', 'name': 'News Analysis', 'name_yo': 'Ìtúpalẹ̀ Ìròyìn', 'parent': 'opinion',
            'desc': 'Deep Nigerian political, economic, and global commentary.',
            'desc_yo': 'Ìtúpalẹ̀ jíjinlẹ̀ lórí òṣèlú, ọrọ̀ ajé àti àgbáyé.',
            'keywords': ['analysis', 'opinion', 'column', 'perspective', 'debate', 'policy'],
            'prefer_features': True,
        },
        {
            'slug': 'imole-editorial-board', 'name': 'Imole Editorial', 'name_yo': 'Èrò Ilé Ìròyìn Imole', 'parent': 'opinion',
            'desc': 'Institutional editorials and public-interest stands from Imole Media House.',
            'desc_yo': 'Ìdúró àti èrò pàtàkì láti ọwọ́ Imole Media House.',
            'keywords': ['editorial', 'governance', 'reform', 'public interest', 'democracy', 'constitution'],
            'prefer_features': True,
        },
        {
            'slug': 'society-and-values', 'name': 'Society & Culture Essays', 'name_yo': 'Àwùjọ & Ìwà Ọmọlúàbí', 'parent': 'opinion',
            'desc': 'Long-read essays on civic duty, Yorùbá ethics, youth, and leadership.',
            'desc_yo': 'Àkọsílẹ̀ lórí ìwà ọmọlúàbí, ìdarí àti ìdàgbàsókè àwùjọ.',
            'keywords': ['society', 'youth', 'leadership', 'ethics', 'community', 'essay', 'feature'],
            'prefer_features': True,
        },
        {
            'slug': 'interviews-profiles', 'name': 'Interviews & Profiles', 'name_yo': 'Ìfọ̀rọ̀wánilẹ́nuwò', 'parent': 'opinion',
            'desc': 'In-depth conversations with governors, elders, founders, and changemakers.',
            'desc_yo': 'Ìjíròrò pẹ̀lú àwọn aṣáájú, àgbààgbà àti olùdásílẹ̀.',
            'keywords': ['interview', 'speaks', 'profile', 'conversation', 'dialogue'],
            'prefer_features': True,
        },
    ],
    'videos': [
        {
            'slug': 'video-nigeria', 'name': 'Imole TV Nigeria', 'name_yo': 'Imole TV Nàìjíríà', 'parent': 'videos',
            'desc': 'Broadcast video reports from across Nigeria.',
            'desc_yo': 'Fídíò ìròyìn láti káàkiri Nàìjíríà.',
            'keywords': ['nigeria', 'oyo', 'osun', 'lagos', 'abuja', 'yoruba'],
            'video_only': True,
        },
        {
            'slug': 'video-yoruba-tv', 'name': 'Imole TV Yorùbá', 'name_yo': 'Imole TV Yorùbá', 'parent': 'videos',
            'desc': 'Yorùbá television bulletins, interviews, and Oyo/Osun field footage.',
            'desc_yo': 'Àwọn ìgbóhùnsáfẹ́fẹ́ tẹlifíṣọ̀n Yorùbá láti Ògbómọ̀ṣọ́, Ìbàdàn àti Èjìgbò.',
            'keywords': ['yoruba', 'yorùbá', 'oyo', 'ibadan', 'ogbomoso', 'osun', 'ejigbo'],
            'video_only': True,
        },
        {
            'slug': 'video-world', 'name': 'World Video', 'name_yo': 'Fídíò Àgbáyé', 'parent': 'videos',
            'desc': 'International video dispatches and breaking footage.',
            'desc_yo': 'Fídíò ìròyìn láti àgbáyé àti àwọn ìṣẹ̀lẹ̀ pàtàkì.',
            'keywords': ['europe', 'united states', 'africa', 'britain', 'world'],
            'video_only': True,
        },
        {
            'slug': 'video-explainers', 'name': 'Explainers & Broadcast Clips', 'name_yo': 'Àlàyé & Fídíò Kúkúrú', 'parent': 'videos',
            'desc': 'Quick visual explainers, studio clips, and breaking highlights.',
            'desc_yo': 'Àlàyé kúkúrú àti àwọn fídíò pàtàkì láti ilé-iṣẹ́ wa.',
            'keywords': ['explainer', 'watch', 'studio', 'highlight', 'clip'],
            'video_only': True,
        },
    ],
    'science': [
        {
            'slug': 'research-discovery', 'name': 'Discovery & Research', 'name_yo': 'Ìwádìí & Àwárí Tuntun', 'parent': 'science',
            'desc': 'Biotech, physics, university breakthroughs, and scientific discoveries.',
            'desc_yo': 'Ìwádìí tuntun láti yunifásítì àti ìmọ̀ sáyẹ́ǹsì.',
            'keywords': ['scientist', 'science', 'research', 'genetics', 'discovery', 'laboratory'],
        },
        {
            'slug': 'space-astronomy', 'name': 'Space & Astronomy', 'name_yo': 'Òfurufú & Ìràwọ̀', 'parent': 'science',
            'desc': 'NASA, satellites, eclipses, African space agencies, and astronomy.',
            'desc_yo': 'NASA, sátẹ́láìtì, òṣùpá àti ìmọ̀ òfurufú.',
            'keywords': ['space', 'nasa', 'satellite', 'moon', 'mars', 'astronomy', 'rocket'],
        },
        {
            'slug': 'medical-science', 'name': 'Medical Science & Biotech', 'name_yo': 'Sáyẹ́ǹsì Ìwòsàn', 'parent': 'science',
            'desc': 'New vaccines, cancer research, genomics, and clinical trials.',
            'desc_yo': 'Àwọn abẹ́rẹ́ àjẹsára tuntun àti ìwádìí ìwòsàn.',
            'keywords': ['cancer', 'vaccine', 'biotech', 'clinical', 'dna', 'medical', 'brain'],
        },
        {
            'slug': 'earth-climate-science', 'name': 'Earth & Climate Science', 'name_yo': 'Sáyẹ́ǹsì Ojú-Ọjọ́', 'parent': 'science',
            'desc': 'Climate modelling, ocean studies, geology, and biodiversity science.',
            'desc_yo': 'Ìwádìí ojú-ọjọ́, òkun àti àyíká ayé.',
            'keywords': ['climate', 'geology', 'earthquake', 'ocean', 'biodiversity', 'carbon'],
        },
    ],
}

# Preserve legacy slug alias if any existing DB uses 'Educational'
SECTION_SUBTOPICS['Educational'] = SECTION_SUBTOPICS['education']


# Flat lookup: topic_slug -> topic dict
TOPIC_BY_SLUG: dict[str, dict] = {}
for _parent_slug, _sub_list in SECTION_SUBTOPICS.items():
    for _t in _sub_list:
        TOPIC_BY_SLUG[_t['slug']] = _t


# Curated keywords for sparse desks so category fronts are rich from day one
CATEGORY_FALLBACK_KEYWORDS: dict[str, list[str]] = {
    'yoruba': ['yorùbá', 'yoruba', 'ìròyìn', 'ìjọba', 'ọ̀yọ́', 'ìbàdàn', 'ogbomoso', 'ọ̀ṣun', 'èjìgbò', 'nàìjíríà'],
    'nigeria': ['nigeria', 'nigerian', 'oyo', 'ogbomoso', 'ibadan', 'osun', 'ejigbo', 'lagos', 'abuja', 'tinubu', 'makinde', 'adeleke'],
    'africa': ['africa', 'african', 'nigeria', 'kenya', 'uganda', 'ghana', 'south africa', 'ecowas', 'sudan', 'congo'],
    'culture': ['culture', 'yoruba', 'heritage', 'palace', 'film', 'music', 'church', 'festival', 'tradition'],
    'earth': ['climate', 'environment', 'weather', 'flood', 'nimet', 'solar', 'power grid', 'agriculture'],
    'opinion': ['analysis', 'opinion', 'debate', 'perspective', 'policy', 'outlook'],
    'science': ['science', 'scientist', 'research', 'space', 'nasa', 'cancer', 'climate'],
}


# Featured homepage quick-jump Imole Media House topics strip (compact, single-row friendly, bilingual!)
HOMEPAGE_EXPLORE_TOPICS: list[dict] = [
    {'slug': 'iroyin-ile-yoruba', 'name': 'Ìròyìn Yorùbá', 'name_yo': 'Ìròyìn Yorùbá'},
    {'slug': 'oyo-ogbomoso-ibadan', 'name': 'Oyo & Ogbomoso', 'name_yo': 'Ọ̀yọ́ & Ògbómọ̀ṣọ́'},
    {'slug': 'osun-ejigbo', 'name': 'Osun & Ejigbo', 'name_yo': 'Ọ̀ṣun & Èjìgbò'},
    {'slug': 'nigeria-news', 'name': 'Nigeria', 'name_yo': 'Nàìjíríà'},
    {'slug': '2027-elections-inec', 'name': '2027 Elections', 'name_yo': 'Ìdìbò 2027'},
    {'slug': 'nigerian-economy-cbn', 'name': 'Economy & CBN', 'name_yo': 'Ọrọ̀ Ajé & CBN'},
    {'slug': 'nigerian-football', 'name': 'Super Eagles', 'name_yo': 'Super Eagles'},
    {'slug': 'ai-and-future-tech', 'name': 'AI & Tech', 'name_yo': 'AI & Ìmọ̀ Ẹ̀rọ'},
    {'slug': 'anti-corruption-efcc', 'name': 'EFCC & Justice', 'name_yo': 'EFCC & Ìdájọ́'},
]


def _localize_topic(t: dict, lang_mode: str) -> dict:
    from app.utils.i18n import normalize_site_language_mode
    if normalize_site_language_mode(lang_mode) == 'yoruba':
        return {
            **t,
            'name': t.get('name_yo') or t['name'],
            'desc': t.get('desc_yo') or t.get('desc', ''),
        }
    return dict(t)


def get_subtopics_for_category(slug: str, lang_mode: str = 'normal') -> list[dict]:
    """Return BBC-style sub-topics strictly belonging to `slug` (localized cleanly for active site language)."""
    if not slug:
        return []
    raw = SECTION_SUBTOPICS.get(slug) or SECTION_SUBTOPICS.get(slug.lower()) or []
    return [_localize_topic(t, lang_mode) for t in raw]


def get_homepage_explore_topics(lang_mode: str = 'normal') -> list[dict]:
    """Return compact localized quick-jump topics for the homepage strip."""
    return [_localize_topic(t, lang_mode) for t in HOMEPAGE_EXPLORE_TOPICS]


def get_topic_by_slug(topic_slug: str, lang_mode: str = 'normal') -> dict | None:
    raw = TOPIC_BY_SLUG.get((topic_slug or '').strip().lower())
    return _localize_topic(raw, lang_mode) if raw else None


def _build_topic_query(topic: dict, parent_category=None, lang_mode: str = 'normal'):
    """Build filtered, ordered SQLAlchemy query for a topic using fast LIMIT checks instead of full COUNT(*)."""
    from sqlalchemy import case
    from sqlalchemy.orm import defer, joinedload
    from app.models.article import Article
    from app.utils.i18n import apply_language_filter

    base_q = apply_language_filter(
        Article.query.filter(Article.status == 'published'),
        Article,
        lang_mode,
    )
    if topic.get('video_only'):
        base_q = base_q.filter(
            or_(
                cast(Article.content_blocks, String).ilike('%"type": "video"%'),
                cast(Article.content_blocks, String).ilike('%"type":"video"%'),
            )
        )

    keywords = [kw for kw in (topic.get('keywords') or []) if kw and kw.strip()]
    conds = []
    for kw in keywords:
        like_pat = f'%{kw}%'
        conds.append(Article.title.ilike(like_pat))
        conds.append(Article.subtitle.ilike(like_pat))
        conds.append(Article.searchable_text.ilike(like_pat))

    if topic.get('prefer_features'):
        conds.append(Article.content_type.in_(['feature', 'article', 'opinion']))
    if topic.get('prefer_breaking'):
        conds.append(Article.is_breaking == True)
        conds.append(Article.is_featured == True)

    matched_q = base_q.filter(or_(*conds)) if conds else base_q
    sample_count = len(matched_q.with_entities(Article.id).limit(6).all())

    # If a specific topic is narrow (< 6 exact hits), blend seamlessly with parent category stories
    if sample_count < 6 and parent_category is not None and not topic.get('video_only'):
        matched_q = base_q.filter(
            or_(Article.category_id == parent_category.id, *conds) if conds else (Article.category_id == parent_category.id)
        )
        sample_count = len(matched_q.with_entities(Article.id).limit(1).all())

    if sample_count == 0:
        matched_q = base_q

    # Rank stories in the parent desk first when parent_category is a specialized desk (e.g. Business, Tech, Sports)
    order_cols = []
    if parent_category is not None and (parent_category.slug or '').lower() not in ('news', 'videos'):
        order_cols.append(case((Article.category_id == parent_category.id, 1), else_=0).desc())
    order_cols.extend([Article.published_at.desc(), Article.id.desc()])

    return matched_q.options(
        joinedload(Article.category),
        defer(Article.searchable_text),
        defer(Article.content_blocks),
        defer(Article.ai_bullets),
    ), order_cols


def query_topic_slice(topic: dict, parent_category=None, page: int = 1, per_page: int = 14, lang_mode: str = 'normal') -> tuple[list, bool]:
    """
    Zero-COUNT(*) topic page fetcher using LIMIT+1 for seamless infinite scroll.
    Ensures page 1 always opens with a story carrying a real hero photograph whenever available.
    """
    matched_q, order_cols = _build_topic_query(topic, parent_category=parent_category, lang_mode=lang_mode)
    rows = (
        matched_q
        .order_by(*order_cols)
        .limit(per_page + 1)
        .offset((page - 1) * per_page)
        .all()
    )
    has_more = len(rows) > per_page
    articles = rows[:per_page]

    if page == 1 and len(articles) > 1 and not articles[0].featured_image:
        with_img_idx = next((i for i, a in enumerate(articles) if a.featured_image), None)
        if with_img_idx is not None:
            articles.insert(0, articles.pop(with_img_idx))

    return articles, has_more


def query_articles_for_topic(topic: dict, parent_category=None, page: int = 1, per_page: int = 14, lang_mode: str = 'normal') -> tuple[list, int]:
    """
    Query published articles for a BBC-style /topic/<slug> front using sharp topic-keyword
    matching + parent-desk relevance weighting, ensuring page 1 always opens with a story
    that carries a real hero photograph whenever available.
    """
    matched_q, order_cols = _build_topic_query(topic, parent_category=parent_category, lang_mode=lang_mode)
    total = matched_q.count()
    articles = (
        matched_q
        .order_by(*order_cols)
        .limit(per_page)
        .offset((page - 1) * per_page)
        .all()
    )

    if page == 1 and len(articles) > 1 and not articles[0].featured_image:
        with_img_idx = next((i for i, a in enumerate(articles) if a.featured_image), None)
        if with_img_idx is not None:
            articles.insert(0, articles.pop(with_img_idx))

    return articles, total
