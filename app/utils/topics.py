"""
Imole Media House (THE LIGHT · Ìròyìn Akékàká) — Nigeria-First & Yorùbá Desk Section Architecture.

Powers:
1. Clean single-row section sub-navigation bars on /category/<slug> and /topic/<slug>
   (NEVER duplicating the global primary category navbar).
2. Dedicated BBC-style topic fronts (/topic/<slug>) for every dropdown item in the
   menu drawer and section sub-nav — zero search box, authentic 1:2:1 category layout.
3. Dedicated Ìròyìn Yorùbá Desk (/category/yoruba) & Southwest Nigeria (Oyo / Ogbomoso / Ibadan / Osun / Ejigbo)
   sub-topics alongside National Nigerian and International reporting.
"""

from __future__ import annotations

from sqlalchemy import String, cast, or_


# Nigeria-First & Bilingual (English + Yorùbá) Category Blueprint
BBC_EXPANDED_CATEGORIES: list[dict] = [
    {'name': 'News', 'slug': 'news', 'description': 'Breaking Nigerian, Oyo & Osun, and international news dispatches from Imole Media House.', 'color': '#C8102E', 'sort_order': 1},
    {'name': 'Yorùbá', 'slug': 'yoruba', 'description': 'Ìròyìn Akékàká ní èdè Yorùbá — Ogbomoso, Ìbàdàn, Èjìgbò, Nàìjíríà àti àgbáyé.', 'color': '#C8102E', 'sort_order': 2},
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


# Curated Sub-Topics per Parent Section (each links to clean /topic/<slug> — NO search box!)
SECTION_SUBTOPICS: dict[str, list[dict]] = {
    'news': [
        {'slug': 'oyo-ogbomoso-ibadan', 'name': 'Oyo · Ogbomoso & Ibadan', 'parent': 'news', 'desc': 'Local reporting from Ogbomoso, Ibadan, and across Oyo State.', 'keywords': ['oyo', 'ibadan', 'ogbomoso', 'makinde', 'olubadan', 'soun', 'lautech', 'oke-ogun', 'ibarapa']},
        {'slug': 'osun-ejigbo', 'name': 'Osun · Ejigbo & Osogbo', 'parent': 'news', 'desc': 'Community, governance, and breaking news across Ejigbo, Osogbo, and Osun State.', 'keywords': ['osun', 'osogbo', 'ejigbo', 'adeleke', 'ife', 'ooni', 'ilesa', 'ede', 'iwo']},
        {'slug': 'nigeria-news', 'name': 'Nigeria National', 'parent': 'news', 'desc': 'Top national stories from Lagos, Abuja, and all 36 states.', 'keywords': ['nigeria', 'nigerian', 'lagos', 'abuja', 'tinubu', 'federal government', 'kano', 'rivers', 'oyo', 'osun']},
        {'slug': 'breaking-dispatches', 'name': 'Breaking News', 'parent': 'news', 'desc': 'Urgent high-impact developments as they unfold.', 'keywords': ['breaking', 'explosion', 'emergency', 'protest', 'collapse', 'crisis', 'attack', 'verdict'], 'prefer_breaking': True},
        {'slug': 'economy-cost-of-living', 'name': 'Cost of Living', 'parent': 'news', 'desc': 'Inflation, fuel prices, salaries, naira, and household economics.', 'keywords': ['inflation', 'salary', 'naira', 'fuel price', 'minimum wage', 'cost of living', 'food price', 'electricity', 'power grid']},
        {'slug': 'courts-and-justice', 'name': 'Courts & Justice', 'parent': 'news', 'desc': 'Supreme Court, EFCC trials, policing, and rule of law.', 'keywords': ['supreme court', 'high court', 'judge', 'trial', 'efcc', 'police', 'arrest', 'sentenced', 'fraud']},
    ],
    'yoruba': [
        {'slug': 'iroyin-ile-yoruba', 'name': 'Ìròyìn Ilẹ̀ Yorùbá', 'parent': 'yoruba', 'desc': 'Ìròyìn tuntun láti Ọ̀yọ́, Ọ̀ṣun, Èkó, Ògùn, Òndó àti Èkìtì.', 'keywords': ['yorùbá', 'yoruba', 'ọ̀yọ́', 'ìbàdàn', 'ogbomoso', 'ọ̀ṣun', 'èjìgbò', 'èkó', 'ìjọba', 'ìpínlẹ̀']},
        {'slug': 'iselu-yoruba', 'name': 'Ìṣèlú & Ìjọba', 'parent': 'yoruba', 'desc': 'Àlàyé lórí ìṣèlú Nàìjíríà, Ààrẹ, àwọn Gómìnà àti ìdìbò.', 'keywords': ['ìṣèlú', 'ààrẹ', 'gómìnà', 'ìjọba', 'ìdìbò', 'iléeṣẹ́', 'tinubu', 'makinde', 'adeleke']},
        {'slug': 'oro-aje-yoruba', 'name': 'Ọrọ̀ Ajé', 'parent': 'yoruba', 'desc': 'Ọjà, náírà, epo rọ̀bì, iṣẹ́ àgbẹ̀ àti ìṣòwò ní Nàìjíríà.', 'keywords': ['ọrọ̀ ajé', 'náírà', 'owó', 'ọjà', 'báǹkì', 'epo', 'ìṣòwò', 'cbn']},
        {'slug': 'ere-idaraya-yoruba', 'name': 'Eré Ìdárayá', 'parent': 'yoruba', 'desc': 'Super Eagles, bọ́ọ̀lù àfẹsẹ̀gbá àti àwọn eré ìdárayá àgbáyé.', 'keywords': ['bọ́ọ̀lù', 'eré ìdárayá', 'super eagles', 'olùkọ́ni', 'ìdíje', 'góòlù', 'premier league']},
        {'slug': 'asa-ati-igbagbo-yoruba', 'name': 'Àṣà, Ìṣẹ̀dálẹ̀ & Ìgbàgbọ́', 'parent': 'yoruba', 'desc': 'Àṣà Yorùbá, ààfin àwọn Ọba, eré onítàn, orin àti ìgbàgbọ́.', 'keywords': ['àṣà', 'ọba', 'ààfin', 'orin', 'fíìmù', 'ìgbàgbọ́', 'ọdún', 'ìtàn']},
    ],
    'nigeria': [
        {'slug': 'oyo-ogbomoso-ibadan', 'name': 'Oyo · Ogbomoso & Ibadan', 'parent': 'nigeria', 'desc': 'Ogbomoso, Ibadan, Oke-Ogun, Oyo town, and Ibarapa.', 'keywords': ['oyo', 'ibadan', 'ogbomoso', 'makinde', 'olubadan', 'soun', 'lautech', 'oke-ogun']},
        {'slug': 'osun-ejigbo', 'name': 'Osun · Ejigbo & Osogbo', 'parent': 'nigeria', 'desc': 'Ejigbo, Osogbo, Ile-Ife, Ilesa, Ede, and Osun State.', 'keywords': ['osun', 'osogbo', 'ejigbo', 'adeleke', 'ife', 'ooni', 'ilesa', 'ede']},
        {'slug': 'lagos-southwest', 'name': 'Lagos & Southwest', 'parent': 'nigeria', 'desc': 'Lagos, Ogun, Ondo, Ekiti, and Southwest regional affairs.', 'keywords': ['lagos', 'ogun', 'ondo', 'ekiti', 'abeokuta', 'akure', 'ado-ekiti', 'sanwo-olu', 'southwest']},
        {'slug': 'abuja-federal', 'name': 'Abuja & Federal', 'parent': 'nigeria', 'desc': 'Aso Rock, Federal Ministries, National Assembly, and Abuja FCT.', 'keywords': ['abuja', 'fct', 'tinubu', 'aso rock', 'federal government', 'minister', 'senate', 'reps']},
        {'slug': 'north-east-south-nigeria', 'name': 'Northern & Eastern States', 'parent': 'nigeria', 'desc': 'Kano, Kaduna, Rivers, Enugu, Anambra, Delta, and nationwide dispatches.', 'keywords': ['kano', 'kaduna', 'rivers', 'enugu', 'anambra', 'delta', 'port harcourt', 'borno', 'katsina']},
    ],
    'politics': [
        {'slug': 'presidency-aso-rock', 'name': 'Presidency & Aso Rock', 'parent': 'politics', 'desc': 'Presidential directives, cabinet decisions, and federal policy.', 'keywords': ['tinubu', 'presidency', 'aso rock', 'federal executive', 'minister', 'shettima', 'president']},
        {'slug': '2027-elections-inec', 'name': '2027 Elections & INEC', 'parent': 'politics', 'desc': 'Road to 2027, INEC updates, party primaries, and campaign moves.', 'keywords': ['2027', 'election', 'inec', 'voter', 'ballot', 'campaign', 'atiku', 'peter obi', 'primaries']},
        {'slug': 'state-governors', 'name': 'State Governors', 'parent': 'politics', 'desc': 'Governance, budgets, and politics across Oyo, Osun, and all 36 states.', 'keywords': ['governor', 'makinde', 'adeleke', 'sanwo-olu', 'state government', 'oyo state', 'osun state', 'lagos state']},
        {'slug': 'national-assembly', 'name': 'National Assembly', 'parent': 'politics', 'desc': 'Senate and House of Representatives bills, hearings, and debates.', 'keywords': ['senate', 'senator', 'lawmaker', 'house of representatives', 'national assembly', 'legislation']},
        {'slug': 'political-parties', 'name': 'Political Parties', 'parent': 'politics', 'desc': 'APC, PDP, ADC, Labour Party, coalitions, and defections.', 'keywords': [' apc ', ' pdp ', ' adc ', 'labour party', 'coalition', 'opposition', 'defection']},
        {'slug': 'foreign-policy', 'name': 'Foreign Policy', 'parent': 'politics', 'desc': 'Diplomacy, ECOWAS, African Union, and UN summits.', 'keywords': ['foreign minister', 'diplomat', 'embassy', 'summit', 'ecowas', 'united nations', 'treaty']},
    ],
    'business': [
        {'slug': 'nigerian-economy-cbn', 'name': 'Nigerian Economy & CBN', 'parent': 'business', 'desc': 'Central Bank of Nigeria policy, naira, GDP, and fiscal reforms.', 'keywords': ['cbn', 'central bank', 'naira', 'economy', 'faac', 'revenue', 'inflation', 'gdp', 'interest rate', 'forex']},
        {'slug': 'energy-oil-gas', 'name': 'Energy, Oil & Gas', 'parent': 'business', 'desc': 'NNPC, Dangote Refinery, OPEC, crude oil, power grid, and gas.', 'keywords': ['crude oil', 'natural gas', 'nnpc', 'dangote', 'refinery', 'opec', 'petrol', 'fuel', 'power grid', 'electricity']},
        {'slug': 'banking-fintech', 'name': 'Banking & Fintech', 'parent': 'business', 'desc': 'Nigerian banks, fintechs, digital payments, and lending.', 'keywords': ['banking', 'commercial bank', 'central bank', 'fintech', 'deposit', 'payment', 'loan', 'credit', 'cbn']},
        {'slug': 'global-markets', 'name': 'Global Markets', 'parent': 'business', 'desc': 'Global stocks, tariffs, commodities, and international finance.', 'keywords': ['market', 'stock', 'shares', 'wall street', 'earnings', 'tariff', 'investor', 'dollar']},
        {'slug': 'work-personal-finance', 'name': 'Work & Finance', 'parent': 'business', 'desc': 'Salaries, taxes, pensions, jobs, and everyday financial decisions.', 'keywords': ['salary', 'worker', 'tax reform', 'pension', 'employment', 'jobs', 'household', 'cost of living']},
    ],
    'sports': [
        {'slug': 'nigerian-football', 'name': 'Nigerian Football', 'parent': 'sports', 'desc': 'Super Eagles, Super Falcons, NPFL, Shooting Stars (3SC), and NFF.', 'keywords': ['super eagles', 'nff', 'npfl', '3sc', 'shooting stars', 'osimhen', 'lookman', 'afcon', 'super falcons']},
        {'slug': 'premier-league', 'name': 'Premier League', 'parent': 'sports', 'desc': 'Arsenal, Liverpool, Chelsea, Man City, Man Utd, and English football.', 'keywords': ['premier league', 'arsenal', 'liverpool', 'chelsea', 'manchester', 'tottenham', 'football']},
        {'slug': 'champions-league-europe', 'name': 'European Football', 'parent': 'sports', 'desc': 'UEFA Champions League, La Liga, Serie A, and continental transfers.', 'keywords': ['champions league', 'real madrid', 'barcelona', 'bayern', 'serie a', 'la liga', 'uefa']},
        {'slug': 'boxing-athletics', 'name': 'Boxing & Athletics', 'parent': 'sports', 'desc': 'Heavyweight boxing, Olympics, track & field, and NBA.', 'keywords': ['boxing', 'heavyweight', 'olympic', 'athletics', 'nba', 'basketball', 'world cup']},
    ],
    'entertainment': [
        {'slug': 'afrobeats-music', 'name': 'Afrobeats & Music', 'parent': 'entertainment', 'desc': 'Afrobeats, Fuji, Gospel, global tours, albums, and awards.', 'keywords': ['music', 'afrobeats', 'fuji', 'gospel', 'burna', 'wizkid', 'davido', 'asake', 'album', 'concert', 'singer']},
        {'slug': 'nollywood-film', 'name': 'Nollywood & Yorùbá Cinema', 'parent': 'entertainment', 'desc': 'Yorùbá blockbusters, Nollywood, Netflix, cinema, and filmmakers.', 'keywords': ['nollywood', 'yoruba movie', 'film', 'movie', 'cinema', 'actor', 'actress', 'netflix', 'box office']},
        {'slug': 'celebrity-lifestyle', 'name': 'Celebrity & Media', 'parent': 'entertainment', 'desc': 'Broadcasting, pop culture, festivals, and trending stories.', 'keywords': ['celebrity', 'award', 'festival', 'television', 'viral', 'wedding', 'entertainment']},
    ],
    'world': [
        {'slug': 'uk-and-europe', 'name': 'UK & Europe', 'parent': 'world', 'desc': 'Britain, Nigerian diaspora in the UK, EU politics, and Europe.', 'keywords': ['britain', 'british', 'london', 'uk', 'europe', 'ukraine', 'russia', 'france', 'germany']},
        {'slug': 'us-and-canada', 'name': 'US & Canada', 'parent': 'world', 'desc': 'White House, US Congress, diaspora affairs, and North America.', 'keywords': ['united states', 'trump', 'washington', 'american', 'white house', 'congress', 'canada']},
        {'slug': 'middle-east', 'name': 'Middle East', 'parent': 'world', 'desc': 'Israel, Gaza, Iran, Gulf states, and regional diplomacy.', 'keywords': ['israel', 'gaza', 'iran', 'middle east', 'saudi', 'syria', 'lebanon', 'ceasefire']},
        {'slug': 'asia-pacific', 'name': 'Asia-Pacific', 'parent': 'world', 'desc': 'China, India, Japan, South Korea, and Indo-Pacific affairs.', 'keywords': ['china', 'india', 'japan', 'korea', 'taiwan', 'asia', 'australia']},
    ],
    'africa': [
        {'slug': 'west-africa-ecowas', 'name': 'West Africa & ECOWAS', 'parent': 'africa', 'desc': 'Nigeria, Ghana, Benin, Senegal, Sahel states, and ECOWAS.', 'keywords': ['ghana', 'ecowas', 'benin', 'senegal', 'niger', 'mali', 'west africa', 'cameroon', 'nigeria']},
        {'slug': 'east-africa', 'name': 'East Africa', 'parent': 'africa', 'desc': 'Kenya, Uganda, Tanzania, Ethiopia, and Horn of Africa.', 'keywords': ['kenya', 'uganda', 'tanzania', 'ethiopia', 'rwanda', 'somalia', 'sudan', 'east africa']},
        {'slug': 'southern-africa', 'name': 'Southern Africa', 'parent': 'africa', 'desc': 'South Africa, Zimbabwe, Zambia, and SADC developments.', 'keywords': ['south africa', 'zimbabwe', 'zambia', 'botswana', 'angola', 'drc', 'congo']},
        {'slug': 'african-economy', 'name': 'African Economy', 'parent': 'africa', 'desc': 'AfCFTA trade, infrastructure, currencies, and investment.', 'keywords': ['african economy', 'afcfta', 'afdb', 'mining', 'naira', 'crude oil', 'investment']},
    ],
    'technology': [
        {'slug': 'ai-and-future-tech', 'name': 'AI & Future Tech', 'parent': 'technology', 'desc': 'Artificial intelligence models, regulation, robotics, and automation.', 'keywords': ['artificial intelligence', ' ai ', 'openai', 'chatgpt', 'claude', 'nvidia', 'robotics']},
        {'slug': 'startups-and-fintech', 'name': 'Nigerian Tech & Fintech', 'parent': 'technology', 'desc': 'Lagos startups, African fintech, digital payments, and venture funding.', 'keywords': ['startup', 'fintech', 'crypto', 'digital payment', 'paystack', 'flutterwave', 'opay', 'moniepoint']},
        {'slug': 'telecoms-mobile', 'name': 'Telecoms & Mobile', 'parent': 'technology', 'desc': 'MTN, Airtel, Glo, 5G networks, Starlink, and smartphones.', 'keywords': ['telecom', 'airtel', 'mtn', 'glo', 'ncc', '5g', 'smartphone', 'starlink', 'broadband']},
        {'slug': 'cybersecurity', 'name': 'Cybersecurity', 'parent': 'technology', 'desc': 'Cyber-attacks, data breaches, and online safety.', 'keywords': ['cyber', 'hacker', 'data breach', 'ransomware', 'phishing', 'online safety']},
    ],
    'culture': [
        {'slug': 'yoruba-heritage-palaces', 'name': 'Yorùbá Heritage & Palaces', 'parent': 'culture', 'desc': 'Royal institutions, Ooni, Alaafin, Soun, Olubadan, and festivals.', 'keywords': ['yoruba', 'ooni', 'alaafin', 'soun', 'olubadan', 'palace', 'heritage', 'festival', 'tradition', 'culture']},
        {'slug': 'faith-and-community', 'name': 'Faith & Community', 'parent': 'culture', 'desc': 'Faith leaders, community milestones, churches, mosques, and civic life.', 'keywords': ['church', 'mosque', 'cleric', 'pastor', 'imam', 'faith', 'community', 'christian', 'muslim']},
        {'slug': 'arts-and-books', 'name': 'Arts, Books & Society', 'parent': 'culture', 'desc': 'Literature, theatre, visual art, and Nigerian thinkers.', 'keywords': ['book', 'author', 'theatre', 'visual art', 'museum', 'history', 'society']},
    ],
    'security': [
        {'slug': 'amotekun-community-safety', 'name': 'Amotekun & Community Safety', 'parent': 'security', 'desc': 'Southwest security network, local vigilance, and policing.', 'keywords': ['amotekun', 'police', 'oyo police', 'osun police', 'arrest', 'suspect', 'kidnap', 'community safety']},
        {'slug': 'defence-military', 'name': 'Defence & Military', 'parent': 'security', 'desc': 'Nigerian Armed Forces, defence operations, and national security.', 'keywords': ['military', 'army', 'soldier', 'defence', 'nscdc', 'troops', 'bandit', 'security forces']},
        {'slug': 'anti-corruption-efcc', 'name': 'Anti-Corruption & EFCC', 'parent': 'security', 'desc': 'EFCC, ICPC, financial crimes, and accountability.', 'keywords': ['efcc', 'icpc', 'fraud', 'corruption', 'money laundering', 'prosecution']},
    ],
    'education': [
        {'slug': 'universities-asuu', 'name': 'Universities (LAUTECH, UI, OAU)', 'parent': 'education', 'desc': 'Nigerian universities, polytechnics, ASUU, and campus policy.', 'keywords': ['lautech', 'university of ibadan', 'oau', 'university', 'asuu', 'polytechnic', 'student', 'tetfund']},
        {'slug': 'waec-jamb-exams', 'name': 'WAEC, JAMB & Schools', 'parent': 'education', 'desc': 'National exams, curriculum updates, and secondary schools.', 'keywords': ['waec', 'jamb', 'neco', 'exam', 'school', 'teacher', 'education']},
        {'slug': 'scholarships-skills', 'name': 'Scholarships & Youth Skills', 'parent': 'education', 'desc': 'Scholarships, bursaries, digital skills, and graduate grants.', 'keywords': ['scholarship', 'bursary', 'fellowship', 'grant', 'training', 'youth']},
    ],
    'health': [
        {'slug': 'public-health', 'name': 'Public Health & Hospitals', 'parent': 'health', 'desc': 'UCH Ibadan, teaching hospitals, vaccines, and health policy.', 'keywords': ['health', 'hospital', 'uch', 'doctor', 'medical', 'vaccine', 'disease', 'nafdac']},
        {'slug': 'wellness-mental-health', 'name': 'Wellness & Care', 'parent': 'health', 'desc': 'Nutrition, maternal care, mental wellbeing, and prevention.', 'keywords': ['mental health', 'nutrition', 'wellness', 'maternal', 'fitness', 'therapy']},
    ],
    'earth': [
        {'slug': 'climate-and-weather', 'name': 'Weather & Climate', 'parent': 'earth', 'desc': 'NiMet forecasts, floods, rainfall, agriculture, and climate.', 'keywords': ['nimet', 'climate', 'weather', 'flood', 'rainfall', 'agriculture', 'environment']},
        {'slug': 'clean-energy', 'name': 'Clean Energy & Solar', 'parent': 'earth', 'desc': 'Solar mini-grids, CNG, power transition, and renewables.', 'keywords': ['solar', 'renewable', 'clean energy', 'power grid', 'cng', 'battery']},
    ],
    'opinion': [
        {'slug': 'analysis-and-commentary', 'name': 'Analysis & Columns', 'parent': 'opinion', 'desc': 'Deep Nigerian political, economic, and global commentary.', 'keywords': ['analysis', 'opinion', 'column', 'perspective', 'debate', 'policy'], 'prefer_features': True},
    ],
    'videos': [
        {'slug': 'video-nigeria', 'name': 'Imole TV Nigeria', 'parent': 'videos', 'desc': 'Broadcast video reports from across Nigeria.', 'keywords': ['nigeria', 'oyo', 'osun', 'lagos', 'abuja', 'yoruba'], 'video_only': True},
        {'slug': 'video-world', 'name': 'World Video', 'parent': 'videos', 'desc': 'International video dispatches and breaking footage.', 'keywords': ['europe', 'united states', 'africa', 'britain', 'world'], 'video_only': True},
    ],
    'science': [
        {'slug': 'research-discovery', 'name': 'Discovery & Research', 'parent': 'science', 'desc': 'Space, biotech, climate science, and university breakthroughs.', 'keywords': ['scientist', 'science', 'research', 'space', 'nasa', 'genetics', 'discovery']},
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


# Featured homepage quick-jump Imole Media House topics strip (Nigeria & Yorùbá First!)
HOMEPAGE_EXPLORE_TOPICS: list[dict] = [
    {'slug': 'iroyin-ile-yoruba', 'name': 'Ìròyìn Yorùbá'},
    {'slug': 'oyo-ogbomoso-ibadan', 'name': 'Oyo & Ogbomoso'},
    {'slug': 'osun-ejigbo', 'name': 'Osun & Ejigbo'},
    {'slug': 'nigeria-news', 'name': 'Nigeria'},
    {'slug': '2027-elections-inec', 'name': '2027 Elections'},
    {'slug': 'nigerian-economy-cbn', 'name': 'Nigerian Economy'},
    {'slug': 'nigerian-football', 'name': 'Super Eagles & Sports'},
    {'slug': 'afrobeats-music', 'name': 'Afrobeats & Culture'},
    {'slug': 'ai-and-future-tech', 'name': 'AI & Tech'},
    {'slug': 'anti-corruption-efcc', 'name': 'EFCC & Justice'},
]


def get_subtopics_for_category(slug: str) -> list[dict]:
    """Return BBC-style sub-topics strictly belonging to `slug` (never repeating top-level categories)."""
    if not slug:
        return []
    return list(SECTION_SUBTOPICS.get(slug) or SECTION_SUBTOPICS.get(slug.lower()) or [])


def get_topic_by_slug(topic_slug: str) -> dict | None:
    return TOPIC_BY_SLUG.get((topic_slug or '').strip().lower())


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
