// Hindi / English for the dashboard. English text is the key; Hindi is looked up
// here. Anything missing stays in English. Choice is remembered in localStorage.

const LANG_KEY = "vrps.lang";
let LANG = localStorage.getItem(LANG_KEY) === "hi" ? "hi" : "en";

const HI = {
  "Choose a leaf image": "पत्ती की फोटो चुनें",
  "Stable ✓ · sample values": "स्थिर ✓ · नमूना मान",
  // Module 1: unit of N, P, K
  "Unit of N, P, K": "N, P, K की इकाई",
  "kg/ha (Soil Health Card)": "kg/ha (मृदा स्वास्थ्य कार्ड)",
  "mg/kg (NPK sensor)": "mg/kg (NPK सेंसर)",
  "What the crop needs (kg/ha)": "फ़सल की ज़रूरत (kg/ha)",
  "Low": "कम", "Medium": "मध्यम", "High": "ज़्यादा",
  "Recommended fertilizer dose (kg/ha)": "सुझाई गई खाद की मात्रा (kg/ha)",
  "N, P, K were not used: they are a soil reading, and this model needs the fertilizer dose. The answer rests on pH and season weather.":
    "N, P, K इस्तेमाल नहीं हुए: ये मिट्टी की रीडिंग हैं, जबकि इस मॉडल को खाद की मात्रा चाहिए. जवाब pH और मौसम के आधार पर है.",
  "Your soil: {levels}. So the crop needs N {n}, P₂O₅ {p}, K₂O {k} kg/ha at sowing.":
    "आपकी मिट्टी: {levels}. इसलिए बुवाई के समय फ़सल को N {n}, P₂O₅ {p}, K₂O {k} kg/ha चाहिए.",
  "live": "लाइव",
  "June-Sept average": "जून-सितंबर का औसत",
  "June-Sept total": "जून-सितंबर की कुल",
  "Now: {now}": "अभी: {now}",
  "Temperature and humidity in the form are live. The prediction uses the June-September average of this place, {avg} (NASA POWER), because a crop grows through the whole season. A value you type yourself is used as typed.":
    "फ़ॉर्म में तापमान और नमी लाइव हैं. प्रेडिक्शन इस जगह के जून-सितंबर के औसत, {avg} (NASA POWER), से होता है, क्योंकि फ़सल पूरे मौसम में उगती है. आप ख़ुद कोई मान लिखें तो वही इस्तेमाल होगा.",
  "Weather used for this answer: June-September average of this place, {w}, not the live values.":
    "इस जवाब में इस जगह का जून-सितंबर का औसत मौसम इस्तेमाल हुआ है: {w}. लाइव मान नहीं.",
  "The season's weather could not be loaded. Type the June-September average temperature and humidity, and the total rainfall.":
    "मौसम का औसत नहीं मिला. जून-सितंबर का औसत तापमान, नमी और कुल बारिश ख़ुद भरें.",

  // rail + topbar
  "Pilot inference console": "पायलट प्रेडिक्शन कंसोल",
  "Local ONNX only. No cloud call for prediction.": "सिर्फ़ लोकल ONNX. प्रेडिक्शन के लिए कोई क्लाउड कॉल नहीं.",
  "Start:": "शुरू करें:",
  "Pilot modules": "पायलट मॉड्यूल",
  "Language": "भाषा",
  "Pilot stack": "पायलट स्टैक",
  "Run each shipped module with the same schema the Android path will use.":
    "हर मॉड्यूल को उसी schema से चलाएँ जो Android ऐप इस्तेमाल करेगा.",
  "checking…": "जाँच हो रही है…",
  "{r} ready · {p} pending": "{r} तैयार · {p} बाकी",
  "API offline": "API बंद है",

  // nav + overview
  "Stack overview": "सभी मॉड्यूल का सार",
  "{n} modules": "{n} मॉड्यूल",
  "All predictions": "सभी प्रेडिक्शन",
  "one page": "एक पेज",
  "ready": "तैयार",
  "pending": "बाकी",
  "All modules": "सभी मॉड्यूल",
  "Module": "मॉड्यूल",
  "Map": "मैप",
  "Task": "काम",
  "Version": "वर्ज़न",
  "State": "स्थिति",
  "classification": "वर्गीकरण",
  "regression": "अनुमान (regression)",

  // module names
  "Soil fertility": "मिट्टी की उर्वरता",
  "Soil moisture (4h)": "मिट्टी की नमी (4 घंटे)",
  "Crop recommendation": "फसल सुझाव",
  "Fertilizer": "खाद सुझाव",
  "Crop yield": "फसल उपज",
  "Pearl millet disease": "बाजरा रोग",

  // all predictions page
  "Refresh all": "सब रीफ़्रेश करें",
  "Results from every module. Change values on each module's own page.":
    "हर मॉड्यूल का नतीजा. वैल्यू हर मॉड्यूल के अपने पेज पर बदलें.",
  "Change values": "वैल्यू बदलें",
  "input: leaf image (upload on the module page)": "इनपुट: पत्ती की फ़ोटो (मॉड्यूल पेज पर अपलोड करें)",
  "inputs": "इनपुट",
  "sample inputs": "सैंपल इनपुट",
  "Module not ready (missing artifacts).": "मॉड्यूल तैयार नहीं है (फ़ाइलें नहीं मिलीं).",
  "No prediction yet. Upload a leaf image on the module page.": "अभी कोई प्रेडिक्शन नहीं. मॉड्यूल पेज पर पत्ती की फ़ोटो अपलोड करें.",
  "No prediction yet.": "अभी कोई प्रेडिक्शन नहीं.",
  "Missing {name}. Fill it on the module page.": "{name} खाली है. इसे मॉड्यूल पेज पर भरें.",
  "refreshing…": "रीफ़्रेश हो रहा है…",
  "{n} updated": "{n} अपडेट हुए",
  "{n} failed": "{n} फ़ेल",
  "refreshed": "रीफ़्रेश किया",
  "module page": "मॉड्यूल पेज",
  "auto on module page": "मॉड्यूल पेज पर लाइव",

  // inputs panel
  "Inputs": "इनपुट",
  "Live inputs": "लाइव इनपुट",
  "Auto-fill live": "लाइव से अपने-आप भरें",
  "Auto-predict": "अपने-आप प्रेडिक्ट करें",
  "Live weather (Temp · Humidity · Rainfall)": "लाइव मौसम (तापमान · नमी · बारिश)",
  "Off: no weather fetch or auto-fill; type Temperature, Humidity, Rainfall by hand":
    "बंद: मौसम नहीं लाया जाएगा; तापमान, नमी, बारिश ख़ुद भरें",
  "NPK · USB serial": "NPK · USB सीरियल",
  "Soil moisture sensor · USB serial": "मिट्टी नमी सेंसर · USB सीरियल",
  "Temp · humidity · rainfall · Open-Meteo": "तापमान · नमी · बारिश · Open-Meteo",
  "Rescan ports": "पोर्ट फिर से खोजें",
  "Connect": "कनेक्ट करें",
  "Disconnect": "डिस्कनेक्ट करें",
  "Fill NPK": "NPK भरें",
  "Fetch": "लाएँ",
  "Fill weather": "मौसम भरें",
  "Live sensor: ON": "लाइव सेंसर: चालू",
  "Live sensor: OFF": "लाइव सेंसर: बंद",
  "Live sensor on/off. Off = type the 9 fields by hand.": "लाइव सेंसर चालू/बंद. बंद = 9 फ़ील्ड ख़ुद भरें.",
  "Leaf image (disease module)": "पत्ती की फ़ोटो (रोग मॉड्यूल)",
  "Run inference": "प्रेडिक्ट करें",
  "Load sample": "सैंपल भरें",
  "Upload a millet leaf image (pearl or finger millet). It is resized to 224x224 and sent straight to the ONNX CNN model.":
    "बाजरा या रागी की पत्ती की फ़ोटो अपलोड करें. इसे 224x224 करके सीधे ONNX CNN मॉडल को भेजा जाता है.",
  "Missing {name}": "{name} खाली है",
  "This module is not ready yet (missing artifacts).": "यह मॉड्यूल अभी तैयार नहीं है (फ़ाइलें नहीं मिलीं).",
  "Inference failed": "प्रेडिक्शन फ़ेल हुआ",
  "Image inference failed": "फ़ोटो से प्रेडिक्शन फ़ेल हुआ",
  "Auto-detect Arduino": "Arduino अपने-आप खोजें",
  "Filled from {src}. Edit to override.": "{src} से भरा गया. बदलने के लिए एडिट करें.",

  // live status
  "waiting for data…": "डेटा का इंतज़ार…",
  "not connected": "कनेक्ट नहीं है",
  "unavailable": "उपलब्ध नहीं",
  "off · manual entry": "बंद · ख़ुद भरें",
  "Live weather is off. Type Temperature, Humidity, Rainfall in the form.":
    "लाइव मौसम बंद है. फ़ॉर्म में तापमान, नमी, बारिश ख़ुद भरें.",
  "Live sensor is off. Type the 9 fields by hand, or click Load sample.":
    "लाइव सेंसर बंद है. 9 फ़ील्ड ख़ुद भरें, या 'सैंपल भरें' दबाएँ.",
  "waiting for moisture line…": "नमी की रीडिंग का इंतज़ार…",
  "sensor not connected": "सेंसर कनेक्ट नहीं है",
  "Checking inputs…": "इनपुट जाँच रहे हैं…",
  "Waiting for NPK sensor": "NPK सेंसर का इंतज़ार",
  "Stabilizing NPK {a}/{b}": "NPK स्थिर हो रहा है {a}/{b}",
  "Waiting for weather": "मौसम का इंतज़ार",
  "Waiting for moisture sensor": "नमी सेंसर का इंतज़ार",
  "Fill all fields": "सारे फ़ील्ड भरें",
  "Settling {s}s": "रुकिए {s} सेकंड",
  "Stable ✓": "स्थिर ✓",
  "values changing · waiting for stable inputs": "वैल्यू बदल रही हैं · स्थिर इनपुट का इंतज़ार",

  // result panel
  "Result": "नतीजा",
  "Set inputs and run. Output mirrors the pilot `infer.py` contract.":
    "इनपुट भरें और चलाएँ. नतीजा पायलट `infer.py` जैसा ही है.",
  "Prediction": "प्रेडिक्शन",
  "confidence": "भरोसा",
  "match": "मेल",
  "Match compares the 7 millets with each other. It is not the chance of a good harvest.":
    "मेल सिर्फ़ 7 मिलेट की आपस में तुलना है. यह अच्छी फसल होने की संभावना नहीं है.",
  "Low confidence: check inputs": "कम भरोसा: इनपुट जाँचें",
  "Online purchase link: {f}": "ऑनलाइन ख़रीदें: {f}",
  // dose calculator (Module 4)
  "Dose calculator": "मात्रा कैलकुलेटर",
  "Field size": "खेत का नाप",
  "acre": "एकड़",
  "bigha": "बीघा",
  "Enter your field size to see how much to buy, when to apply it and the rough cost.":
    "खेत का नाप डालें: कितना ख़रीदना है, कब डालना है और लगभग कितने का पड़ेगा, यह दिखेगा.",
  "Pick the crop type first.": "पहले फसल चुनें.",
  "{f}: {k} kg per acre": "{f}: {k} किलो प्रति एकड़",
  "For your {a} {u}: {kg} kg": "आपके {a} {u} के लिए: {kg} किलो",
  "About {b} bag(s) of {bk} kg": "लगभग {b} बोरी ({bk} किलो वाली)",
  " + {x} kg": " + {x} किलो",
  "Less than one {bk} kg bag": "{bk} किलो की एक बोरी से कम",
  "When to apply": "कब डालें",
  "Also needed: {f}, {kg} kg in all ({k} kg per acre), about {c}. {main} does not cover the crop's {n} need.":
    "साथ में चाहिए: {f}, कुल {kg} किलो ({k} किलो प्रति एकड़), लगभग {c}. {main} से फसल की {n} की ज़रूरत पूरी नहीं होती.",
  "{f} gives no phosphorus (P). Test your soil, then choose the unit of the soil reading above to get a product with phosphorus.":
    "{f} में फ़ॉस्फ़ोरस (P) नहीं होता. मिट्टी की जाँच कराएँ, फिर ऊपर जाँच की इकाई चुनें, ताकि फ़ॉस्फ़ोरस वाली खाद मिले.",
  "The dose is set for your soil test.": "मात्रा आपकी मिट्टी की जाँच के हिसाब से है.",
  "Usual dose for average soil: no soil test was used.": "यह औसत मिट्टी की आम मात्रा है: मिट्टी की जाँच नहीं दी गई.",
  "Approximate cost: {c}": "अनुमानित लागत: {c}",
  "Reference price {p} per {bk} kg bag.": "Reference दाम {p} प्रति {bk} किलो बोरी.",
  "Based on: {crop} needs {n}-{p}-{k} kg/ha of N-P₂O₅-K₂O; {f} ({g}) is dosed to meet the {by} need.":
    "आधार: {crop} को {n}-{p}-{k} किलो/हेक्टेयर N-P₂O₅-K₂O चाहिए; {f} ({g}) की मात्रा {by} की ज़रूरत से तय की गई है.",

  // field labels
  "N": "नाइट्रोजन (N)",
  "P": "फ़ॉस्फ़ोरस (P)",
  "K": "पोटैशियम (K)",
  "ph": "pH",
  "Temperature": "तापमान",
  "Humidity": "हवा में नमी",
  "Rainfall": "बारिश",
  "Moisture": "मिट्टी की नमी",
  "Nitrogen": "नाइट्रोजन",
  "Potassium": "पोटैशियम",
  "Phosphorous": "फ़ॉस्फ़ोरस",
  "Soil Type": "मिट्टी का प्रकार",
  "Crop Type": "फसल का प्रकार",
  "Crop_Year": "फसल वर्ष",
  "Area": "क्षेत्रफल",
  "Annual_Rainfall": "सालाना बारिश",
  "Crop": "फसल",
  "Season": "मौसम",

  // dropdown values (shown as "English (Hindi)"; the value sent stays English)
  "Black": "काली",
  "Clayey": "चिकनी",
  "Loamy": "दोमट",
  "Red": "लाल",
  "Sandy": "रेतीली",
  "Barnyard Millet": "सांवा",
  "Finger Millet": "रागी / मंडुआ",
  "Foxtail Millet": "कंगनी",
  "Kodo Millet": "कोदो",
  "Little Millet": "कुटकी",
  "Pearl Millet": "बाजरा",
  "Proso Millet": "चीना",
  "Sorghum": "ज्वार",
  // Module 3 result check
  "Result check": "नतीजे की जाँच",
  "Checking published ranges…": "प्रकाशित रेंज जाँची जा रही है…",
  "All inputs are inside the published range for {crop}.": "सभी इनपुट {crop} की प्रकाशित रेंज के अंदर हैं.",
  "Outside the published range for {crop}:": "{crop} की प्रकाशित रेंज से बाहर:",
  "range": "रेंज",
  "Crops whose published range fits all inputs: {list}": "जिन फसलों की प्रकाशित रेंज में सभी इनपुट आते हैं: {list}",
  "No crop's published range fits all inputs.": "किसी भी फसल की प्रकाशित रेंज में सभी इनपुट नहीं आते.",
  "Gemini agrees": "Gemini सहमत है",
  "Gemini is not sure": "Gemini पक्का नहीं है",
  "Gemini disagrees": "Gemini असहमत है",
  "Gemini's best crop: {crop}": "Gemini के हिसाब से सबसे अच्छी फसल: {crop}",
  "AI second opinion ({model}), not ground truth.": "AI की दूसरी राय ({model}), पक्का सच नहीं.",
  "Gemini check is off: set GEMINI_API_KEY in dashboard/.env and restart.": "Gemini जाँच बंद है: dashboard/.env में GEMINI_API_KEY डालें और दोबारा चालू करें.",
  "Asking Gemini…": "Gemini से पूछ रहे हैं…",
  "Ask Gemini (AI second opinion)": "Gemini से पूछें (AI की दूसरी राय)",

  // Gemini judges the millets shown
  "Gemini agrees: at least one of these millets fits": "Gemini सहमत है: इनमें से कम से कम एक मिलेट सही है",
  "Gemini disagrees: none of these millets fits": "Gemini असहमत है: इनमें से कोई भी मिलेट सही नहीं है",
  "Best: {crop}": "सबसे अच्छा: {crop}",
  "Can also be grown: {list}": "ये भी उगा सकते हैं: {list}",

  // Module 4: Gemini judges the fertilizer
  "Gemini agrees: this fertilizer fits": "Gemini सहमत है: यह खाद सही है",
  "Gemini disagrees: this fertilizer does not fit": "Gemini असहमत है: यह खाद सही नहीं है",
  "Best fertilizer: {f}": "सबसे सही खाद: {f}",
  "Can also be used: {list}": "ये खाद भी चल सकती हैं: {list}",

  // Module 3: top 2 millets, or all that fit looked-up values
  "Top 2 millets for these conditions": "इन हालात के लिए सबसे सही 2 मिलेट",
  "Also possible: {crop}": "यह भी हो सकता है: {crop}",
  "Close too: {crop}, only {f} {v} is outside its range ({a}–{b})": "यह भी पास है: {crop}, सिर्फ़ {f} {v} इसकी रेंज ({a}–{b}) से बाहर है",
  "These millets' published ranges fit your values: any of them can be right": "आपकी वैल्यू इन मिलेट की प्रकाशित रेंज में आती हैं: इनमें से कोई भी सही हो सकता है",
  "The only millet whose published range fits your values": "सिर्फ़ इसी मिलेट की प्रकाशित रेंज में आपकी सभी वैल्यू आती हैं",
  "On dataset rows kept out of training, the right millet is one of the first 2 in {p} of 100.": "ट्रेनिंग से बाहर रखी डेटासेट की 100 में से {p} पंक्तियों में सही मिलेट पहले 2 में होता है.",
  "Where are these values from?": "ये वैल्यू कहाँ से हैं?",
  "My field (sensor, soil report, weather)": "मेरे खेत से (सेंसर, मिट्टी रिपोर्ट, मौसम)",
  "Google or a guide book": "Google या किसी गाइड से",
  "values from Google or a guide book": "वैल्यू Google या गाइड से",
  "At {a} of {b} real places kept out of training, the first millet is grown in that district.": "ट्रेनिंग से बाहर रखी {b} असली जगहों में से {a} पर पहला मिलेट उस ज़िले में सच में उगता है.",

  // Module 3: field context (district, season, soil type)
  "Field context (optional)": "खेत की जानकारी (ज़रूरी नहीं)",
  "Not used by the model itself. Checked against government district records and ICAR-IIMR soil guidance.":
    "मॉडल इसका इस्तेमाल नहीं करता. इसे सरकारी ज़िला रिकॉर्ड और ICAR-IIMR की मिट्टी गाइड से मिलाया जाता है.",
  "Field context is not available.": "खेत की जानकारी अभी उपलब्ध नहीं है.",
  "Your state": "राज्य",
  "District": "ज़िला",
  "Select state": "राज्य चुनें",
  "Select district": "ज़िला चुनें",
  "Select a state first": "पहले राज्य चुनें",
  "Kharif": "खरीफ़",
  "Rabi": "रबी",
  "Zaid": "ज़ायद",
  "Whole year": "पूरे साल",
  "Soil type": "मिट्टी का प्रकार",
  "Select soil type": "मिट्टी चुनें",
  "Millet": "मिलेट",
  "Your district and season": "आपका ज़िला और मौसम",
  "Your soil": "आपकी मिट्टी",
  "Grown here this season ({n} years on record)": "इस ज़िले में इसी मौसम में उगाया जाता है ({n} साल का रिकॉर्ड)",
  "Grown in this district ({n} years on record)": "इस ज़िले में उगाया जाता है ({n} साल का रिकॉर्ड)",
  "Grown here, but in: {list}": "यहाँ उगाया जाता है, पर दूसरे मौसम में: {list}",
  "Not recorded in this district": "इस ज़िले में रिकॉर्ड नहीं है",
  "No records for this state": "इस राज्य का रिकॉर्ड नहीं है",
  "No district records for this millet": "इस मिलेट का ज़िला रिकॉर्ड नहीं है",
  "District not given": "ज़िला नहीं चुना",
  "Suitable soil": "सही मिट्टी",
  "Less suitable soil": "कम सही मिट्टी",
  "Soil not named in guidance": "गाइड में इस मिट्टी का नाम नहीं",
  "Soil not given": "मिट्टी नहीं चुनी",
  "Considering your field: {crop} (model's own pick: {model})": "आपके खेत के हिसाब से: {crop} (मॉडल का अपना जवाब: {model})",
  "The model's pick fits your field records.": "मॉडल का जवाब आपके खेत के रिकॉर्ड से मेल खाता है.",
  "No record supports a different millet; the model's pick stays.": "किसी दूसरे मिलेट के पक्ष में रिकॉर्ड नहीं है; मॉडल का जवाब ही रहेगा.",
  "Based on government district records 1997–2015 and ICAR-IIMR soil guidance; this check has no measured accuracy.":
    "सरकारी ज़िला रिकॉर्ड (1997–2015) और ICAR-IIMR मिट्टी गाइड पर आधारित; इस जाँच की कोई मापी हुई accuracy नहीं है.",
};

// t("{n} modules", {n: 6}) -> Hindi or English, placeholders filled.
function t(en, vars) {
  let s = (LANG === "hi" && HI[en]) || en;
  if (vars) for (const [k, v] of Object.entries(vars)) s = s.split(`{${k}}`).join(v);
  return s;
}

// For values we must keep in English (dropdown options): "Pearl Millet (बाजरा)".
function tBoth(en) {
  return LANG === "hi" && HI[en] ? `${en} (${HI[en]})` : en;
}

// Static text in index.html: data-i18n / data-i18n-title / data-i18n-aria hold the English.
function applyStaticText() {
  document.documentElement.lang = LANG;
  for (const el of document.querySelectorAll("[data-i18n]")) el.textContent = t(el.dataset.i18n);
  for (const el of document.querySelectorAll("[data-i18n-title]")) el.title = t(el.dataset.i18nTitle);
  for (const el of document.querySelectorAll("[data-i18n-aria]")) el.setAttribute("aria-label", t(el.dataset.i18nAria));
  for (const btn of document.querySelectorAll(".lang-switch button")) {
    btn.setAttribute("aria-pressed", btn.dataset.lang === LANG ? "true" : "false");
  }
}

function setLang(lang) {
  LANG = lang === "hi" ? "hi" : "en";
  localStorage.setItem(LANG_KEY, LANG);
  applyStaticText();
  if (typeof onLangChange === "function") onLangChange();
}

document.addEventListener("click", (e) => {
  const btn = e.target.closest && e.target.closest(".lang-switch button");
  if (btn) setLang(btn.dataset.lang);
});
