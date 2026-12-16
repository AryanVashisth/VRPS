// Hindi / English text for the whole app. Every visible word goes through t(); model labels go
// through label(). The choice is stored on this phone only (localStorage 'vrps.lang').
const KEY = 'vrps.lang';

const EN = {
  app_name: 'VRPS Field',
  hello: 'Namaste',
  home_lead: 'Choose what you want to check. Everything works on this phone, even without internet.',
  lang_title: 'Choose your language',
  lang_lead: 'You can change it any time in Settings.',
  lang_switch: 'हिं',
  lang_switch_label: 'हिन्दी में बदलें',
  nav_home: 'Home', nav_history: 'History', nav_settings: 'Settings',
  back: 'Back',
  online: 'Online', offline: 'Offline',
  loading: 'Loading...',
  working: 'Working...',
  running: 'Checking on this phone...',
  more_details: 'More details',
  required: 'required',
  optional: 'optional',
  weather_btn: 'Fill today\'s weather',
  weather_from: (p) => `Weather for ${p.place}${p.at ? `, ${p.at}` : ''}`,
  weather_need_location: 'Set your farm location first (Settings).',
  cached_weather: (p) => `${p.temp}°C, humidity ${p.hum}% at ${p.place}`,
  error_title: 'Could not check',
  fill_required: 'Fill in the boxes marked in red.',

  // home tiles
  t_crop: 'Which millet should I sow?', d_crop: 'From soil N, P, K',
  t_disease: 'Is my leaf sick?', d_disease: 'Take a photo of a bajra leaf',
  t_fertilizer: 'Which fertilizer to use?', d_fertilizer: 'And where to buy it',
  t_soil: 'How fertile is my soil?', d_soil: 'From a soil test',
  t_moisture: 'Does the field need water?', d_moisture: 'Soil moisture now and in 4 hours',
  t_yield: 'How much bajra will I get?', d_yield: 'Expected yield for your district',

  // shared field labels
  f_N: 'Nitrogen (N)', f_P: 'Phosphorus (P)', f_K: 'Potassium (K)', f_pH: 'Soil pH',
  f_temp: 'Temperature', f_hum: 'Air humidity', f_rain: 'Rain this season', f_irrigated: 'Water source',
  f_moisture: 'Soil moisture', u_mgkg: 'mg/kg', u_c: '°C', u_pct: '%', u_mm: 'mm',
  irrig_unknown: 'Not sure', irrig_yes: 'Irrigated', irrig_no: 'Rain only',

  // crop
  crop_lead: 'Enter the N, P, K reading from your soil sensor or soil card. The app compares it with the fertilizer doses recommended for Uttar Pradesh.',
  crop_submit: 'Show the best millet',
  crop_best: 'Best match for your soil',
  crop_weak: 'Weak match',
  crop_weak_note: 'Your reading is far from every recommended dose. Get a soil test before deciding.',
  crop_score: (p) => `Match ${p.score} out of 100`,
  crop_others: 'Other choices',
  crop_none: 'No recommendation',
  crop_equal: 'Some of these match your soil N, P, K as closely as the top answer. Ask your agriculture officer which suits your field.',
  crop_why: 'Why (in English)',
  crop_notes: 'Notes (in English)',
  crop_unverified: 'Not recommended yet: no verified UP dose for',
  crop_suit: 'Weather and soil suitability',

  // disease
  disease_lead: 'Take a clear close-up photo of one bajra (pearl millet) leaf in daylight. The photo stays on this phone.',
  disease_camera: 'Take photo', disease_gallery: 'Choose from gallery',
  disease_submit: 'Check the leaf',
  disease_no_photo: 'Take or choose a photo first.',
  disease_conf: (p) => `Model confidence ${p.pct}`,
  disease_scores: 'Score for each condition',
  disease_note: 'Tested on dataset photos only, not yet on field photos. This is not a diagnosis: show the leaf to an agriculture officer before spraying.',
  disease_no_millet: 'This does not look like a bajra leaf',
  disease_no_millet_tip: 'Retake the photo: one bajra leaf, close up, filling most of the picture.',
  disease_uncertain: 'Cannot tell clearly',
  disease_uncertain_tip: 'Take a sharper photo of the affected part in good light.',
  advice_Healthy: 'No disease seen on this leaf. Keep checking the crop every week.',
  advice_Rust: 'Rust: small reddish-brown pustules. Ask your agriculture officer which fungicide to use.',
  advice_Blast: 'Blast: grey or brown spots with dark edges. Ask your agriculture officer before spraying.',
  'advice_Downy mildew': 'Downy mildew (green ear): pull out and destroy badly affected plants. Use treated seed next season.',

  // fertilizer
  fert_lead: 'Enter your soil and weather values. The model names a fertilizer; check the dose with your soil card or agriculture officer.',
  fert_submit: 'Show fertilizer',
  fert_result: 'Suggested fertilizer',
  fert_soil: 'Soil type', fert_crop: 'Crop', fert_pick_crop: 'Choose the crop',
  fert_buy: 'Buy online',
  fert_buy_on: (p) => `Buy on ${p.platform}`,
  fert_price: 'Price not checked. Compare the price per kg and the NPK grade on the listing before you buy.',
  fert_subsidy: 'Urea and DAP are subsidised. A licensed dealer or cooperative sells them at a fixed price and is usually cheaper than online.',
  fert_offline: 'You are offline. Buy links will work when internet is back.',
  fert_note: 'Trained on 99 example rows only. It names a fertilizer, not the dose.',
  fert_other: 'Other possible fertilizers',

  // soil fertility
  soil_lead: 'Enter the values from your soil test card. Only N, P, K and pH are needed; the app fills in the rest if left blank.',
  soil_more: 'More soil test values (optional)',
  soil_submit: 'Check fertility',
  soil_result: 'Your soil is',
  soil_filled: 'Filled in by the app',
  advice_less: 'Add organic manure (FYM/compost) and follow the soil card dose. Test the soil again next season.',
  advice_fertile: 'Soil is in good condition. Follow the recommended dose; do not over-apply fertilizer.',
  advice_high: 'Soil is very fertile. You may need less fertilizer than usual; follow the soil card.',

  // moisture
  moist_lead: 'Enter the soil moisture reading from your sensor (in %). Save a reading every 4 hours to see the trend.',
  moist_soil: 'Soil type', moist_soil_unknown: 'Not sure',
  moist_now: 'Soil moisture now',
  moist_save: 'Save this reading on the phone',
  moist_submit: 'Check moisture',
  moist_in4h: 'In 4 hours',
  moist_about: (p) => `about ${p.v}% (±${p.band})`,
  moist_status_Low: 'Dry: give water', moist_status_Moderate: 'Moisture is fine', moist_status_High: 'Wet: do not water',
  moist_status_unknown: 'Choose the soil type to get watering advice',
  moist_irrigate: (p) => `About ${p.mm} mm of water fills the top 30 cm of soil back up.`,
  moist_wait: 'No water needed now. Take the next reading within 4 hours.',
  moist_no: 'Do not irrigate. The soil is already full of water.',
  moist_recent: 'Your recent readings',
  moist_none: 'No readings saved yet.',
  moist_why: 'For 4 hours ahead, the last reading is more accurate than the model on test data, so it is used as the forecast.',
  moist_model: 'Model estimate',
  moist_used: (p) => `Earlier readings used: ${p.list}`,
  moist_used_none: 'No earlier reading 4 h or 24 h ago; the model filled the gaps.',
  moist_clear: 'Delete saved readings',

  // yield
  yield_lead: 'Choose your district. The last recorded year is filled in for you; change the values if you know them.',
  yield_district: 'District', yield_pick: 'Choose district', yield_year: 'Year', yield_area: 'Bajra area (district)',
  yield_prev: 'Last year\'s yield', u_ha: 'hectare', u_kgha: 'kg per hectare',
  yield_submit: 'Show expected yield',
  yield_result: 'Expected yield',
  yield_vs: (p) => `${p.diff} kg/ha ${p.up ? 'more' : 'less'} than last year`,
  yield_same: 'About the same as last year',
  yield_prod: (p) => `District production about ${p.t} tonnes`,
  yield_note: 'District average from 1966-2017 data. The model is only slightly better than last year\'s yield on test data.',
  yield_unknown_district: 'This district is not in the data, so the estimate is less reliable.',

  // history
  hist_title: 'Your checks on this phone',
  hist_none: 'No checks yet. Results you get appear here.',
  hist_clear: 'Delete history',
  hist_confirm: 'Delete all saved results on this phone?',

  // settings
  set_lang: 'Language',
  set_loc: 'Farm location (for weather)',
  set_loc_none: 'No farm location set.',
  set_loc_is: (p) => `Farm location: ${p.name}`,
  set_search_ph: 'Village, town or district',
  set_search: 'Search', set_myloc: 'Use my location', set_forget: 'Forget location',
  set_searching: 'Searching...', set_nothing: 'No place found',
  set_loc_note: 'Stored only on this phone, rounded to about 1 km, and sent only to the weather service when you ask for weather.',
  set_check: 'App check',
  set_check_lead: 'Checks that every model file in the app is complete and unchanged.',
  set_check_run: 'Run check', set_checking: 'Checking...',
  set_check_ok: (p) => `All ${p.n} files verified.`,
  set_check_bad: (p) => `${p.n} file(s) failed: ${p.list}`,
  set_privacy: 'Privacy',
  privacy: [
    'All checks run on this phone. Photos, soil values and results are never uploaded.',
    'The app has no passwords or keys. It contacts only the free Open-Meteo weather service, and only when you ask for weather.',
    'Buy links open the Amazon or Flipkart website in your browser.',
    'This is a research pilot. Results are a guide, not a replacement for a soil lab or an agriculture officer.',
  ],
  version: (p) => `Version ${p.v}`,
};

const HI = {
  app_name: 'VRPS फील्ड',
  hello: 'नमस्ते',
  home_lead: 'जो जांचना है, उसे चुनें। सब कुछ इसी फ़ोन पर चलता है, बिना इंटरनेट के भी।',
  lang_title: 'अपनी भाषा चुनें',
  lang_lead: 'इसे सेटिंग में कभी भी बदल सकते हैं।',
  lang_switch: 'EN',
  lang_switch_label: 'Switch to English',
  nav_home: 'होम', nav_history: 'इतिहास', nav_settings: 'सेटिंग',
  back: 'वापस',
  online: 'ऑनलाइन', offline: 'ऑफ़लाइन',
  loading: 'खुल रहा है...',
  working: 'जांच हो रही है...',
  running: 'इसी फ़ोन पर जांच हो रही है...',
  more_details: 'और जानकारी',
  required: 'ज़रूरी',
  optional: 'वैकल्पिक',
  weather_btn: 'आज का मौसम भरें',
  weather_from: (p) => `${p.place} का मौसम${p.at ? `, ${p.at}` : ''}`,
  weather_need_location: 'पहले सेटिंग में खेत की जगह चुनें।',
  cached_weather: (p) => `${p.place}: ${p.temp}°C, नमी ${p.hum}%`,
  error_title: 'जांच नहीं हो सकी',
  fill_required: 'लाल निशान वाले खाने भरें।',

  t_crop: 'कौन सा मिलेट बोएं?', d_crop: 'मिट्टी के N, P, K से',
  t_disease: 'क्या पत्ती में रोग है?', d_disease: 'बाजरा की पत्ती की फ़ोटो लें',
  t_fertilizer: 'कौन सी खाद डालें?', d_fertilizer: 'और कहाँ से खरीदें',
  t_soil: 'मिट्टी कितनी उपजाऊ है?', d_soil: 'मिट्टी जांच के मान से',
  t_moisture: 'क्या खेत को पानी चाहिए?', d_moisture: 'मिट्टी की नमी अभी और 4 घंटे बाद',
  t_yield: 'बाजरा की कितनी पैदावार होगी?', d_yield: 'आपके ज़िले की अनुमानित पैदावार',

  f_N: 'नाइट्रोजन (N)', f_P: 'फॉस्फोरस (P)', f_K: 'पोटाश (K)', f_pH: 'मिट्टी का pH',
  f_temp: 'तापमान', f_hum: 'हवा की नमी', f_rain: 'इस मौसम की बारिश', f_irrigated: 'पानी का साधन',
  f_moisture: 'मिट्टी की नमी', u_mgkg: 'mg/kg', u_c: '°C', u_pct: '%', u_mm: 'मिमी',
  irrig_unknown: 'पता नहीं', irrig_yes: 'सिंचाई', irrig_no: 'सिर्फ़ बारिश',

  crop_lead: 'मिट्टी सेंसर या मृदा स्वास्थ्य कार्ड से N, P, K भरें। ऐप इसे उत्तर प्रदेश के लिए सुझाई गई खाद की मात्रा से मिलाता है।',
  crop_submit: 'सबसे अच्छा मिलेट दिखाएं',
  crop_best: 'आपकी मिट्टी के लिए सबसे सही',
  crop_weak: 'कमज़ोर मिलान',
  crop_weak_note: 'आपका मान सुझाई गई किसी भी मात्रा से मेल नहीं खाता। फ़ैसले से पहले मिट्टी की जांच कराएं।',
  crop_score: (p) => `मिलान ${p.score} / 100`,
  crop_others: 'दूसरे विकल्प',
  crop_none: 'कोई सुझाव नहीं',
  crop_equal: 'इनमें से कुछ आपकी मिट्टी के N, P, K से उतना ही मेल खाते हैं जितना सबसे ऊपर वाला। आपके खेत के लिए कौन सा सही है, कृषि अधिकारी से पूछें।',
  crop_why: 'कारण (अंग्रेज़ी में)',
  crop_notes: 'टिप्पणी (अंग्रेज़ी में)',
  crop_unverified: 'अभी सुझाव नहीं: उ.प्र. की प्रमाणित मात्रा नहीं मिली',
  crop_suit: 'मौसम और मिट्टी की उपयुक्तता',

  disease_lead: 'दिन की रोशनी में बाजरा की एक पत्ती की साफ़, पास से फ़ोटो लें। फ़ोटो इसी फ़ोन पर रहती है।',
  disease_camera: 'फ़ोटो लें', disease_gallery: 'गैलरी से चुनें',
  disease_submit: 'पत्ती जांचें',
  disease_no_photo: 'पहले फ़ोटो लें या चुनें।',
  disease_conf: (p) => `मॉडल का भरोसा ${p.pct}`,
  disease_scores: 'हर स्थिति का स्कोर',
  disease_note: 'यह सिर्फ़ डेटासेट की फ़ोटो पर जांचा गया है, खेत की फ़ोटो पर अभी नहीं। यह पक्का निदान नहीं है: दवा छिड़कने से पहले कृषि अधिकारी को पत्ती दिखाएं।',
  disease_no_millet: 'यह बाजरा की पत्ती नहीं लगती',
  disease_no_millet_tip: 'फिर से फ़ोटो लें: बाजरा की एक पत्ती, पास से, जो फ़ोटो का ज़्यादातर हिस्सा भरे।',
  disease_uncertain: 'साफ़ नहीं बता सकते',
  disease_uncertain_tip: 'रोग वाले हिस्से की अच्छी रोशनी में साफ़ फ़ोटो लें।',
  advice_Healthy: 'इस पत्ती पर कोई रोग नहीं दिखा। हर हफ़्ते फ़सल देखते रहें।',
  advice_Rust: 'रतुआ: छोटे लाल-भूरे दाने। कौन सी फफूंदनाशक दवा डालें, यह कृषि अधिकारी से पूछें।',
  advice_Blast: 'ब्लास्ट: गहरे किनारे वाले भूरे या स्लेटी धब्बे। दवा छिड़कने से पहले कृषि अधिकारी से पूछें।',
  'advice_Downy mildew': 'हरित बाली रोग: ज़्यादा रोगी पौधे उखाड़कर नष्ट करें। अगली बार उपचारित बीज बोएं।',

  fert_lead: 'मिट्टी और मौसम के मान भरें। मॉडल खाद का नाम बताता है; मात्रा मृदा कार्ड या कृषि अधिकारी से पक्की करें।',
  fert_submit: 'खाद दिखाएं',
  fert_result: 'सुझाई गई खाद',
  fert_soil: 'मिट्टी का प्रकार', fert_crop: 'फ़सल', fert_pick_crop: 'फ़सल चुनें',
  fert_buy: 'ऑनलाइन खरीदें',
  fert_buy_on: (p) => `${p.platform} पर खरीदें`,
  fert_price: 'कीमत जांची नहीं गई है। खरीदने से पहले लिस्टिंग पर प्रति किलो कीमत और NPK ग्रेड मिलाएं।',
  fert_subsidy: 'यूरिया और डीएपी पर सरकारी सब्सिडी है। लाइसेंसी विक्रेता या सहकारी समिति इन्हें तय कीमत पर बेचते हैं, जो अक्सर ऑनलाइन से सस्ती होती है।',
  fert_offline: 'इंटरनेट नहीं है। इंटरनेट आने पर खरीदने के लिंक चलेंगे।',
  fert_note: 'सिर्फ़ 99 उदाहरणों पर सिखाया गया। यह खाद का नाम बताता है, मात्रा नहीं।',
  fert_other: 'दूसरी संभावित खादें',

  soil_lead: 'मृदा स्वास्थ्य कार्ड के मान भरें। सिर्फ़ N, P, K और pH ज़रूरी हैं; बाकी खाली छोड़ने पर ऐप खुद भर देगा।',
  soil_more: 'मिट्टी जांच के और मान (वैकल्पिक)',
  soil_submit: 'उर्वरता जांचें',
  soil_result: 'आपकी मिट्टी',
  soil_filled: 'ऐप ने भरे',
  advice_less: 'गोबर की खाद या कम्पोस्ट डालें और मृदा कार्ड के अनुसार खाद दें। अगले मौसम में फिर से मिट्टी जांच कराएं।',
  advice_fertile: 'मिट्टी अच्छी हालत में है। सुझाई गई मात्रा ही डालें, ज़्यादा खाद न डालें।',
  advice_high: 'मिट्टी बहुत उपजाऊ है। शायद सामान्य से कम खाद लगेगी; मृदा कार्ड के अनुसार चलें।',

  moist_lead: 'सेंसर से मिट्टी की नमी (%) भरें। रुझान देखने के लिए हर 4 घंटे पर रीडिंग सेव करें।',
  moist_soil: 'मिट्टी का प्रकार', moist_soil_unknown: 'पता नहीं',
  moist_now: 'अभी मिट्टी की नमी',
  moist_save: 'यह रीडिंग फ़ोन में सेव करें',
  moist_submit: 'नमी जांचें',
  moist_in4h: '4 घंटे बाद',
  moist_about: (p) => `लगभग ${p.v}% (±${p.band})`,
  moist_status_Low: 'सूखी: पानी दें', moist_status_Moderate: 'नमी ठीक है', moist_status_High: 'गीली: पानी न दें',
  moist_status_unknown: 'सिंचाई की सलाह के लिए मिट्टी का प्रकार चुनें',
  moist_irrigate: (p) => `लगभग ${p.mm} मिमी पानी से ऊपर की 30 सेमी मिट्टी फिर से भर जाएगी।`,
  moist_wait: 'अभी पानी की ज़रूरत नहीं। 4 घंटे के अंदर अगली रीडिंग लें।',
  moist_no: 'सिंचाई न करें। मिट्टी में पहले से पूरा पानी है।',
  moist_recent: 'आपकी हाल की रीडिंग',
  moist_none: 'अभी कोई रीडिंग सेव नहीं है।',
  moist_why: '4 घंटे आगे के लिए पिछली रीडिंग, टेस्ट डेटा पर मॉडल से ज़्यादा सही रही, इसलिए वही अनुमान के रूप में दिखाई जाती है।',
  moist_model: 'मॉडल का अनुमान',
  moist_used: (p) => `पहले की रीडिंग इस्तेमाल हुई: ${p.list}`,
  moist_used_none: '4 या 24 घंटे पहले की रीडिंग नहीं मिली; कमी मॉडल ने भरी।',
  moist_clear: 'सेव रीडिंग हटाएं',

  yield_lead: 'अपना ज़िला चुनें। आख़िरी दर्ज साल के मान अपने आप भर जाएंगे; पता हो तो बदल दें।',
  yield_district: 'ज़िला', yield_pick: 'ज़िला चुनें', yield_year: 'साल', yield_area: 'बाजरा का रकबा (ज़िला)',
  yield_prev: 'पिछले साल की पैदावार', u_ha: 'हेक्टेयर', u_kgha: 'किलो प्रति हेक्टेयर',
  yield_submit: 'अनुमानित पैदावार दिखाएं',
  yield_result: 'अनुमानित पैदावार',
  yield_vs: (p) => `पिछले साल से ${p.diff} किलो/हेक्टेयर ${p.up ? 'ज़्यादा' : 'कम'}`,
  yield_same: 'लगभग पिछले साल जितनी',
  yield_prod: (p) => `ज़िले का कुल उत्पादन लगभग ${p.t} टन`,
  yield_note: '1966-2017 के ज़िला औसत आंकड़ों पर आधारित। टेस्ट डेटा पर मॉडल पिछले साल की पैदावार से थोड़ा ही बेहतर है।',
  yield_unknown_district: 'यह ज़िला डेटा में नहीं है, इसलिए अनुमान कम भरोसेमंद है।',

  hist_title: 'इस फ़ोन पर आपकी जांचें',
  hist_none: 'अभी कोई जांच नहीं हुई। आपके नतीजे यहाँ दिखेंगे।',
  hist_clear: 'इतिहास हटाएं',
  hist_confirm: 'इस फ़ोन के सारे सेव नतीजे हटाएं?',

  set_lang: 'भाषा',
  set_loc: 'खेत की जगह (मौसम के लिए)',
  set_loc_none: 'खेत की जगह नहीं चुनी गई।',
  set_loc_is: (p) => `खेत की जगह: ${p.name}`,
  set_search_ph: 'गाँव, कस्बा या ज़िला',
  set_search: 'खोजें', set_myloc: 'मेरी जगह इस्तेमाल करें', set_forget: 'जगह भूल जाएं',
  set_searching: 'खोज रहे हैं...', set_nothing: 'कोई जगह नहीं मिली',
  set_loc_note: 'सिर्फ़ इसी फ़ोन में, लगभग 1 किमी तक गोल करके रखी जाती है, और सिर्फ़ मौसम मांगने पर मौसम सेवा को भेजी जाती है।',
  set_check: 'ऐप जांच',
  set_check_lead: 'जांचता है कि ऐप की हर मॉडल फ़ाइल पूरी और बिना बदलाव के है।',
  set_check_run: 'जांच चलाएं', set_checking: 'जांच हो रही है...',
  set_check_ok: (p) => `सभी ${p.n} फ़ाइलें सही हैं।`,
  set_check_bad: (p) => `${p.n} फ़ाइल(ें) ख़राब: ${p.list}`,
  set_privacy: 'निजता',
  privacy: [
    'सारी जांच इसी फ़ोन पर होती है। फ़ोटो, मिट्टी के मान और नतीजे कहीं अपलोड नहीं होते।',
    'ऐप में कोई पासवर्ड या चाबी नहीं है। यह सिर्फ़ मुफ़्त Open-Meteo मौसम सेवा से जुड़ता है, और वह भी सिर्फ़ मौसम मांगने पर।',
    'खरीदने के लिंक आपके ब्राउज़र में Amazon या Flipkart की वेबसाइट खोलते हैं।',
    'यह एक शोध पायलट है। नतीजे सलाह भर हैं, मिट्टी लैब या कृषि अधिकारी की जगह नहीं।',
  ],
  version: (p) => `संस्करण ${p.v}`,
};

// Model output labels (values stay in English inside the models; only the display changes).
const LABELS = {
  hi: {
    // soil fertility
    'Less Fertile': 'कम उपजाऊ', Fertile: 'उपजाऊ', 'Highly Fertile': 'बहुत उपजाऊ',
    // disease
    Healthy: 'स्वस्थ', Rust: 'रतुआ (रस्ट)', Blast: 'ब्लास्ट', 'Downy mildew': 'हरित बाली रोग (डाउनी मिल्ड्यू)', 'Not millet': 'बाजरा नहीं',
    // millets
    pearl_millet: 'बाजरा', proso_millet: 'चीना (प्रोसो मिलेट)', barnyard_millet: 'सांवा (बार्नयार्ड मिलेट)',
    finger_millet: 'रागी (मंडुआ)', foxtail_millet: 'कंगनी', little_millet: 'कुटकी', kodo_millet: 'कोदो', sorghum: 'ज्वार',
    rainfed: 'बारानी', irrigated: 'सिंचित', 'UP plains': 'उ.प्र. मैदानी क्षेत्र',
    // fertilizers
    Urea: 'यूरिया', DAP: 'डीएपी (DAP)', '28-28': 'NPK 28-28-0', '20-20': 'NPK 20-20-0', '17-17-17': 'NPK 17-17-17',
    '14-35-14': 'NPK 14-35-14', '10-26-26': 'NPK 10-26-26',
    // soil and crop types (fertilizer model)
    Black: 'काली', Clayey: 'चिकनी', Loamy: 'दोमट', Red: 'लाल', Sandy: 'बलुई',
    Barley: 'जौ', Cotton: 'कपास', 'Ground Nuts': 'मूंगफली', Maize: 'मक्का', Millets: 'मिलेट (मोटा अनाज)', 'Oil seeds': 'तिलहन',
    Paddy: 'धान', Pulses: 'दलहन', Sugarcane: 'गन्ना', Tobacco: 'तंबाकू', Wheat: 'गेहूं',
    // FAO-56 soils (moisture)
    loamy_sand: 'बलुई दोमट', silt: 'गाद (सिल्ट)', silty_clay: 'गादयुक्त चिकनी',
    // soil test fields
    N: 'नाइट्रोजन (N)', P: 'फॉस्फोरस (P)', K: 'पोटाश (K)', ph: 'pH', ec: 'विद्युत चालकता (EC)', oc: 'जैविक कार्बन (OC)',
    S: 'सल्फ़र (S)', zn: 'ज़िंक (Zn)', fe: 'आयरन (Fe)', cu: 'कॉपर (Cu)', Mn: 'मैंगनीज़ (Mn)', B: 'बोरॉन (B)',
    // history module names
    Low: 'सूखी मिट्टी', Moderate: 'नमी ठीक', High: 'गीली मिट्टी', uncertain: 'साफ़ नहीं',
    crop: 'मिलेट सुझाव', disease: 'पत्ती रोग', fertilizer: 'खाद', soil: 'मिट्टी उर्वरता', moisture: 'मिट्टी नमी', yield: 'बाजरा पैदावार',
  },
  en: {
    '28-28': 'NPK 28-28-0', '20-20': 'NPK 20-20-0', '17-17-17': 'NPK 17-17-17', '14-35-14': 'NPK 14-35-14', '10-26-26': 'NPK 10-26-26',
    DAP: 'DAP', pearl_millet: 'Pearl millet (Bajra)', proso_millet: 'Proso millet', barnyard_millet: 'Barnyard millet (Sanwa)',
    finger_millet: 'Finger millet (Ragi)', foxtail_millet: 'Foxtail millet', little_millet: 'Little millet', kodo_millet: 'Kodo millet',
    sorghum: 'Sorghum (Jowar)', rainfed: 'rainfed', irrigated: 'irrigated',
    loamy_sand: 'Loamy sand', silt: 'Silt', silty_clay: 'Silty clay',
    N: 'Nitrogen (N)', P: 'Phosphorus (P)', K: 'Potassium (K)', ph: 'pH', ec: 'Electrical conductivity (EC)', oc: 'Organic carbon (OC)',
    S: 'Sulphur (S)', zn: 'Zinc (Zn)', fe: 'Iron (Fe)', cu: 'Copper (Cu)', Mn: 'Manganese (Mn)', B: 'Boron (B)',
    Low: 'Dry soil', Moderate: 'Moisture fine', High: 'Wet soil', uncertain: 'Not clear',
    crop: 'Millet choice', disease: 'Leaf disease', fertilizer: 'Fertilizer', soil: 'Soil fertility', moisture: 'Soil moisture', yield: 'Bajra yield',
  },
};

const DICTS = { en: EN, hi: HI };

export function chosen() { return localStorage.getItem(KEY) === 'en' || localStorage.getItem(KEY) === 'hi'; }
export function lang() { return localStorage.getItem(KEY) === 'en' ? 'en' : 'hi'; }
export function setLang(l) {
  localStorage.setItem(KEY, l === 'en' ? 'en' : 'hi');
  document.documentElement.lang = lang();
}
export function locale() { return lang() === 'hi' ? 'hi-IN' : 'en-IN'; }

export function t(key, params) {
  const d = DICTS[lang()];
  const v = key in d ? d[key] : EN[key];
  if (v === undefined) return key;
  return typeof v === 'function' ? v(params || {}) : v;
}
export function label(value) {
  if (value === null || value === undefined) return '';
  const s = String(value);
  return LABELS[lang()][s] ?? s;
}
