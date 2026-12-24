// English / Hindi for the whole console.
// Only what is SHOWN is translated: text nodes, placeholders, titles, aria-labels and the page
// title. Input values, select values and everything sent to the models stay in English, so
// predictions are identical in both languages. <pre>/<code> (raw model output) is not translated.
// The choice is saved in localStorage ("vrps_lang") and applies on every page.
(function () {
  const KEY = "vrps_lang";
  let lang = localStorage.getItem(KEY) === "hi" ? "hi" : "en";

  // ---- exact strings ------------------------------------------------------------------
  const EXACT = {
    "VRPS Pilot Console": "VRPS पायलट कंसोल",
    "Pilot inference console": "पायलट अनुमान कंसोल",
    "Pilot modules": "पायलट मॉड्यूल",
    "Stack overview": "मुख्य पृष्ठ (सभी मॉड्यूल)",
    "Pilot stack": "पायलट मॉड्यूल",
    "All modules": "सभी मॉड्यूल",
    "Run each shipped module with the same schema the Android path will use.":
      "हर मॉड्यूल को उन्हीं इनपुट के साथ चलाएँ जो Android ऐप में उपयोग होंगे।",
    "Module": "मॉड्यूल", "Map": "मूल क्रम", "Task": "कार्य", "Version": "संस्करण", "State": "स्थिति",
    "Status": "स्थिति", "checking…": "जाँच हो रही है…",
    "Live feed": "लाइव फ़ीड", "serial": "सीरियल", "NPK Automation": "NPK स्वचालन",
    "Soil fertility": "मिट्टी की उर्वरता", "Soil moisture (4h)": "मिट्टी की नमी (4 घंटे)",
    "Crop recommendation": "फसल सिफारिश", "Fertilizer": "उर्वरक", "Crop yield": "फसल उपज",
    "Pearl millet disease": "बाजरा पत्ती रोग",
    "ready": "तैयार", "pending": "लंबित", "classification": "वर्गीकरण", "regression": "संख्यात्मक अनुमान",
    "Inputs": "इनपुट", "Result": "परिणाम", "Run inference": "अनुमान चलाएँ", "Load sample": "नमूना मान भरें",
    "Use live Arduino readings": "Arduino की लाइव रीडिंग उपयोग करें",
    "Set inputs and run. Output mirrors the pilot `infer.py` contract.":
      "इनपुट भरें और चलाएँ। परिणाम पायलट infer.py जैसा ही है।",
    "Manual mode: enter the values and click Run inference.": "मैनुअल मोड: मान भरें और 'अनुमान चलाएँ' दबाएँ।",
    "Using the values typed in the form.": "फ़ॉर्म में भरे गए मान उपयोग हो रहे हैं।",
    "Console unreachable.": "कंसोल से संपर्क नहीं हो पा रहा।",
    "Holdout notes": "परीक्षण टिप्पणियाँ", "Artifacts present": "मॉडल फ़ाइलें मौजूद", "Pending build": "बनना बाकी",
    "Prediction": "अनुमान", "Raw output": "मूल आउटपुट", "Confidence": "विश्वास स्तर", "Accuracy": "सटीकता",
    "Bajra MAE": "बाजरा MAE", "Persistence MAE": "पिछला-मान MAE",
    "running…": "चल रहा है…", "auto: running…": "स्वतः: चल रहा है…",
    // inputs
    "Temperature": "तापमान", "Humidity": "आर्द्रता", "Moisture": "नमी", "Nitrogen": "नाइट्रोजन",
    "Phosphorous": "फॉस्फोरस", "Phosphorus": "फॉस्फोरस", "Potassium": "पोटैशियम",
    "Soil Type": "मिट्टी का प्रकार", "Crop Type": "फसल का प्रकार", "Rainfall": "वर्षा", "District": "ज़िला",
    "Crop_Year": "फसल वर्ष", "Area_ha": "क्षेत्रफल (हेक्टेयर)", "Previous_Yield_kg_ha": "पिछली उपज (kg/ha)",
    "lag_0": "अभी की नमी (lag_0)", "lag_1": "15 मिनट पहले (lag_1)", "lag_4": "1 घंटा पहले (lag_4)",
    "lag_16": "4 घंटे पहले (lag_16)", "lag_96": "24 घंटे पहले (lag_96)",
    "mean_last_4h": "पिछले 4 घंटे का औसत", "std_last_4h": "पिछले 4 घंटे का उतार-चढ़ाव",
    "delta_1": "15 मिनट में बदलाव", "delta_4": "1 घंटे में बदलाव",
    "Irrigated? (selects rainfed / irrigated UP references)": "सिंचित? (वर्षा-आधारित / सिंचित UP संदर्भ चुनता है)",
    "Not specified (compare both)": "निर्दिष्ट नहीं (दोनों की तुलना)", "Yes (irrigated)": "हाँ (सिंचित)",
    "No (rainfed)": "नहीं (वर्षा-आधारित)",
    "Seasonal rainfall for millet (mm, optional)": "मिलेट हेतु मौसमी वर्षा (mm, वैकल्पिक)",
    "Soil type (optional, e.g. sandy loam)": "मिट्टी का प्रकार (वैकल्पिक, जैसे बलुई दोमट)",
    // model outputs
    "Less Fertile": "कम उपजाऊ", "Fertile": "उपजाऊ", "Highly Fertile": "अत्यधिक उपजाऊ",
    "Healthy": "स्वस्थ", "Rust": "रतुआ (Rust)", "Blast": "झुलसा (Blast)", "Downy mildew": "मृदुरोमिल आसिता (Downy mildew)",
    "Urea": "यूरिया", "DAP": "डीएपी (DAP)",
    // disease
    "Leaf image (disease module)": "पत्ती की फ़ोटो (रोग मॉड्यूल)",
    "Upload a photo of one pearl millet leaf. The model predicts Healthy, Rust, Blast or Downy mildew; any other object (car, tomato, person ...) is answered with \"No pearl millet leaf detected\".":
      "बाजरे की एक पत्ती की फ़ोटो अपलोड करें। मॉडल स्वस्थ, रतुआ, झुलसा या मृदुरोमिल आसिता बताता है; किसी और चीज़ (कार, टमाटर, व्यक्ति …) पर उत्तर होगा \"बाजरे की पत्ती नहीं मिली\"।",
    "No pearl millet leaf detected": "बाजरे की पत्ती नहीं मिली",
    "No pearl millet leaf detected: the image is unlike every pearl millet leaf the model was trained on. No disease is predicted. Upload a clear close-up photo of one pearl millet leaf.":
      "बाजरे की पत्ती नहीं मिली: यह फ़ोटो मॉडल की सीखी हुई किसी भी बाजरा पत्ती जैसी नहीं है। कोई रोग नहीं बताया गया। बाजरे की एक पत्ती की साफ़, पास से ली गई फ़ोटो अपलोड करें।",
    "no disease predicted": "कोई रोग अनुमानित नहीं", "not detected": "नहीं मिला",
    "Image check": "फ़ोटो जाँच", "Leaf condition": "पत्ती की स्थिति",
    "Disease module expects an image upload or feature vector": "रोग मॉड्यूल के लिए फ़ोटो अपलोड करें",
    // live feed
    "Serial monitor lines in, quality gate, stable values, predictions out.":
      "सीरियल मॉनिटर की लाइनें → गुणवत्ता जाँच → स्थिर मान → अनुमान।",
    "Sensor values": "सेंसर मान", "Variable": "चर", "Latest raw": "नवीनतम कच्चा मान", "Stable value": "स्थिर मान",
    "Age": "कितना पुराना", "Predictions from live values": "लाइव मानों से अनुमान",
    "Fields no sensor fills yet": "जिन फ़ील्ड को अभी कोई सेंसर नहीं भरता", "Incoming lines": "आने वाली लाइनें",
    "nothing rejected": "कुछ भी अस्वीकार नहीं", "No accepted readings yet.": "अभी तक कोई स्वीकृत रीडिंग नहीं।",
    "no site yet": "अभी कोई स्थल नहीं", "no site label": "स्थल का नाम नहीं", "waiting for bridge": "ब्रिज की प्रतीक्षा",
    "Reset session": "सत्र रीसेट करें", "Lines read / unusable": "पढ़ी गई / अनुपयोगी लाइनें", "pass rate": "स्वीकृति दर",
    "lines": "लाइनें", "Last line": "अंतिम लाइन", "Stability": "स्थिरता",
    "accepted": "स्वीकृत", "rejected": "अस्वीकृत", "waiting": "प्रतीक्षा", "stopped": "रुका हुआ",
    "Disconnected": "डिस्कनेक्ट", "connected": "जुड़ा है", "ok": "ठीक", "stale": "पुराना", "settling": "स्थिर हो रहा है",
    // NPK automation
    "CSV upload or Arduino USB → soil fertility + MILLETIQ millet recommendation (Uttar Pradesh references) → prediction history.":
      "CSV अपलोड या Arduino USB → मिट्टी की उर्वरता + MILLETIQ मिलेट सिफारिश (उत्तर प्रदेश संदर्भ) → अनुमान इतिहास।",
    "A. Input source": "A. इनपुट स्रोत", "B. Hardware status": "B. हार्डवेयर स्थिति",
    "C. Sensor readings": "C. सेंसर रीडिंग", "D. Environmental data": "D. पर्यावरण डेटा",
    "E. Prediction results": "E. अनुमान परिणाम", "F. CSV processing summary": "F. CSV प्रोसेसिंग सारांश",
    "CSV Upload": "CSV अपलोड", "CSV upload": "CSV अपलोड", "Upload NPK CSV": "NPK CSV अपलोड करें",
    "Connect Arduino Uno": "Arduino Uno जोड़ें",
    "Current mode: CSV Upload. Choose a file below; the preview appears before predictions run.":
      "वर्तमान मोड: CSV अपलोड। नीचे फ़ाइल चुनें; अनुमान से पहले पूर्वावलोकन दिखेगा।",
    "Current mode: Arduino USB.": "वर्तमान मोड: Arduino USB।",
    "NPK sensor CSV (needs N / P / K columns; pH, Temperature, Humidity, Rainfall, Timestamp optional)":
      "NPK सेंसर CSV (N / P / K कॉलम ज़रूरी; pH, तापमान, आर्द्रता, वर्षा, समय वैकल्पिक)",
    "no file": "कोई फ़ाइल नहीं", "Serial port": "सीरियल पोर्ट", "Latest reading": "नवीनतम रीडिंग",
    "Latitude": "अक्षांश", "Longitude": "देशांतर", "Set farm location": "खेत का स्थान सेट करें",
    "Refresh weather": "मौसम ताज़ा करें", "weather": "मौसम", "weather OK": "मौसम ठीक",
    "Air temperature": "हवा का तापमान", "Air humidity": "हवा की आर्द्रता", "Soil pH": "मिट्टी का pH",
    "Soil pH class": "मिट्टी pH श्रेणी", "slightly acid": "हल्की अम्लीय", "neutral": "उदासीन",
    "slightly alkaline": "हल्की क्षारीय", "No CSV processed yet.": "अभी कोई CSV प्रोसेस नहीं हुई।",
    "Prediction history & export": "अनुमान इतिहास और डाउनलोड", "View prediction history": "अनुमान इतिहास देखें",
    "Download latest prediction (CSV)": "नवीनतम अनुमान डाउनलोड करें (CSV)",
    "Download current CSV batch results (CSV)": "वर्तमान CSV बैच के परिणाम डाउनलोड करें (CSV)",
    "Download complete prediction history (CSV)": "पूरा अनुमान इतिहास डाउनलोड करें (CSV)",
    "Clear history": "इतिहास मिटाएँ", "Time (UTC)": "समय (UTC)", "area": "क्षेत्र",
    // millet recommendation (MILLETIQ)
    "MILLET RECOMMENDATION · Uttar Pradesh references": "मिलेट सिफारिश · उत्तर प्रदेश संदर्भ",
    "Recommended millet (UP references)": "अनुशंसित मिलेट (UP संदर्भ)", "Top 3 millet matches": "शीर्ष 3 मिलेट मिलान",
    "Match score": "मिलान अंक", "NPK similarity": "NPK समानता", "Cultivation suitability": "खेती उपयुक्तता",
    "Cultivation suitability (environment)": "खेती उपयुक्तता (पर्यावरण)", "NPK reference similarity": "NPK संदर्भ समानता",
    "Environmental assessment": "पर्यावरण आकलन", "Factor": "कारक", "Value": "मान", "Optimum": "उत्तम सीमा",
    "Match": "मिलान", "Seasonal rainfall": "मौसमी वर्षा", "Not ranked": "क्रम में नहीं", "Reference": "संदर्भ",
    "Reading (mg/kg)": "रीडिंग (mg/kg)", "Difference": "अंतर", "Reference dose → mg/kg": "संदर्भ मात्रा → mg/kg",
    "Verification": "सत्यापन", "verified": "सत्यापित", "Source": "स्रोत", "Where": "स्रोत में कहाँ",
    "Agricultural reference source": "कृषि संदर्भ स्रोत", "Explanation": "व्याख्या", "Millet": "मिलेट",
    "Millet top 3": "शीर्ष 3 मिलेट", "Message": "संदेश", "Cultivation": "खेती",
    "not assessed (no seasonal figure)": "आकलन नहीं (मौसमी आँकड़ा नहीं)",
    "units converted (both mg/kg)": "इकाइयाँ बदली गईं (दोनों mg/kg)",
    "Humidity is recorded but not scored: the IIMR/UP sources give no numeric humidity requirement for the verified varieties.":
      "आर्द्रता दर्ज है पर अंक नहीं दिए गए: IIMR/UP स्रोतों में सत्यापित किस्मों के लिए आर्द्रता की कोई संख्यात्मक आवश्यकता नहीं दी गई है।",
    "Rainfall not assessed: no seasonal rainfall given (the weather API's 30-day total is not a seasonal figure). Set it in data/millet/millet_config.json, VRPS_SEASONAL_RAINFALL_MM, a CSV column or the form.":
      "वर्षा का आकलन नहीं: मौसमी वर्षा नहीं दी गई (मौसम API का 30 दिन का कुल मौसमी आँकड़ा नहीं है)। इसे data/millet/millet_config.json, VRPS_SEASONAL_RAINFALL_MM, CSV कॉलम या फ़ॉर्म में भरें।",
    "NPK units are unconfirmed. Values are passed through unchanged: software test only.":
      "NPK इकाइयाँ पुष्ट नहीं हैं। मान बिना बदले भेजे गए: केवल सॉफ़्टवेयर परीक्षण।",
    "NPK units from the probe are not yet confirmed against the training data: treat results as a software test.":
      "प्रोब की NPK इकाइयाँ अभी प्रशिक्षण डेटा से पुष्ट नहीं हैं: परिणामों को सॉफ़्टवेयर परीक्षण मानें।",
    "NPK reference similarity = how close the sensor reading is to the published UP fertilizer dose (converted to mg/kg; a dose is not a soil-test value). Cultivation suitability = whether temperature, pH and rainfall suit the crop. They answer different questions.":
      "NPK संदर्भ समानता = सेंसर रीडिंग प्रकाशित UP उर्वरक मात्रा (mg/kg में बदली गई; मात्रा मिट्टी-जाँच मान नहीं है) के कितने पास है। खेती उपयुक्तता = तापमान, pH और वर्षा फसल के अनुकूल हैं या नहीं। दोनों अलग प्रश्नों के उत्तर हैं।",
    "Units: the published kg/ha doses are converted to mg/kg (N / 2.24; P2O5 x 0.4364 / 2.24; K2O x 0.8301 / 2.24) before comparing with the mg/kg readings. Note: the reference is a fertilizer dose (what to add), the sensor measures what is already in the soil, so a close match is a reference match, not proof of soil suitability.":
      "इकाइयाँ: प्रकाशित kg/ha मात्राएँ mg/kg रीडिंग से तुलना से पहले mg/kg में बदली जाती हैं (N / 2.24; P2O5 x 0.4364 / 2.24; K2O x 0.8301 / 2.24)। ध्यान दें: संदर्भ उर्वरक की मात्रा है (कितना डालना है), सेंसर मिट्टी में पहले से मौजूद मात्रा मापता है, इसलिए नज़दीकी मिलान केवल संदर्भ मिलान है, मिट्टी की उपयुक्तता का प्रमाण नहीं।",
    "Method: MILLETIQ reference matching: NPK similarity to verified Uttar Pradesh fertilizer doses (N 30%, P 30%, K 30%) + environment 10% (FAO EcoCrop).":
      "विधि: MILLETIQ संदर्भ मिलान: सत्यापित उत्तर प्रदेश उर्वरक मात्राओं से NPK समानता (N 30%, P 30%, K 30%) + पर्यावरण 10% (FAO EcoCrop)।",
    "Matching tolerance ±10 mg/kg (0–3 very close, 4–7 good, 8–10 within tolerance, more = reduced similarity). Conversion: kg/ha converted to mg/kg: N = N / 2.24; P = P2O5 x 0.4364 / 2.24; K = K2O x 0.8301 / 2.24. Status:":
      "मिलान सहनशीलता ±10 mg/kg (0–3 बहुत नज़दीक, 4–7 अच्छा, 8–10 सहनशीलता के भीतर, अधिक = कम समानता)। रूपांतरण: kg/ha से mg/kg: N = N / 2.24; P = P2O5 x 0.4364 / 2.24; K = K2O x 0.8301 / 2.24। स्थिति:",
    "±10 range": "±10 सीमा",
    // prediction history table headers (display only; CSV downloads keep these English names)
    "timestamp_utc": "समय (UTC)", "input_source": "इनपुट स्रोत", "prediction_id": "अनुमान ID",
    "nitrogen": "नाइट्रोजन", "phosphorus": "फॉस्फोरस", "potassium": "पोटैशियम", "soil_ph": "मिट्टी pH",
    "temperature_c": "तापमान °C", "humidity_pct": "आर्द्रता %", "rainfall_mm": "वर्षा mm",
    "soil_fertility": "मिट्टी की उर्वरता", "fertility_confidence": "उर्वरता विश्वास",
    "recommended_millet": "अनुशंसित मिलेट", "millet_match_score": "मिलेट मिलान अंक",
    "millet_npk_similarity": "मिलेट NPK समानता", "millet_suitability": "मिलेट उपयुक्तता",
    "millet_top3": "शीर्ष 3 मिलेट", "data_status": "डेटा स्थिति", "recommended_crop": "अनुशंसित फसल",
    "crop_confidence": "फसल विश्वास", "millet_status": "मिलेट स्थिति", "millet_reference": "मिलेट संदर्भ",
    "ph_source": "pH स्रोत", "weather_source": "मौसम स्रोत", "rainfall_source": "वर्षा स्रोत",
    "batch_id": "बैच ID", "sensor_timestamp": "सेंसर समय",
    // fertilizer: buy online
    "Buy online:": "ऑनलाइन खरीदें:",
    "Price not verified. Compare price per kg and check the NPK grade on the listing before buying.":
      "कीमत सत्यापित नहीं है। खरीदने से पहले प्रति किलो कीमत की तुलना करें और लिस्टिंग पर NPK ग्रेड जाँचें।",
    "Urea and DAP are subsidised in India and sold at a controlled maximum retail price through licensed dealers and cooperatives; a dealer is usually cheaper than online listings.":
      "भारत में यूरिया और DAP पर सब्सिडी है और ये लाइसेंसधारी डीलरों व सहकारी समितियों से नियंत्रित अधिकतम खुदरा मूल्य पर मिलते हैं; डीलर से खरीदना आमतौर पर ऑनलाइन से सस्ता होता है।",
    "No internet connection: the buy links work again when you are online.":
      "इंटरनेट कनेक्शन नहीं है: ऑनलाइन होने पर खरीद लिंक फिर से काम करेंगे।",
    // rail
    "📱 Phone access: off": "📱 फ़ोन एक्सेस: बंद", "📱 Phone access: on": "📱 फ़ोन एक्सेस: चालू",
    "Restart with": "फिर से शुरू करें", "Local ONNX only. No cloud call for prediction.":
      "केवल स्थानीय ONNX। अनुमान के लिए कोई क्लाउड कॉल नहीं।", "Start:": "शुरू करें:", "(add": "(जोड़ें",
    "for phone access)": "फ़ोन एक्सेस के लिए)",
  };

  // ---- phrases inside longer, dynamic text (longest first) ----------------------------
  const PHRASES = [
    ["Prediction updates automatically on each new reading.", "हर नई रीडिंग पर अनुमान अपने-आप अपडेट होता है।"],
    ["Prediction updates automatically.", "अनुमान अपने-आप अपडेट होता है।"],
    [": left empty, filled by the model's imputer (approximate).", ": खाली छोड़ा गया, मॉडल इन्हें अपने-आप भरता है (अनुमानित)।"],
    ["Not enough sensor history yet for", "अभी इनके लिए पर्याप्त सेंसर इतिहास नहीं:"],
    ["a soil moisture reading from the Arduino in the last 15 min", "पिछले 15 मिनट में Arduino से मिट्टी की नमी की रीडिंग"],
    ["Type over any value to change it.", "बदलने के लिए किसी भी मान पर लिखें।"],
    ["Filled for you:", "आपके लिए भरा गया:"],
    ["UP-specific NPK reference not yet verified", "UP के लिए NPK संदर्भ अभी सत्यापित नहीं"],
    ["outside tolerance (reduced similarity)", "सहनशीलता से बाहर (कम समानता)"],
    ["the reading is far from every verified reference", "रीडिंग हर सत्यापित संदर्भ से दूर है"],
    ["Rainfall = total of the last 30 days.", "वर्षा = पिछले 30 दिनों का कुल।"],
    ["(recorded, not scored)", "(दर्ज, अंक नहीं)"],
    ["(rainfall not assessed)", "(वर्षा का आकलन नहीं)"],
    ["cultivation suitability", "खेती उपयुक्तता"], ["within tolerance", "सहनशीलता के भीतर"],
    ["very close match", "बहुत नज़दीकी मिलान"], ["good match", "अच्छा मिलान"], ["weak match", "कमज़ोर मिलान"],
    ["weak_match", "कमज़ोर मिलान"], ["highly suitable", "अत्यधिक उपयुक्त"], ["not suitable", "उपयुक्त नहीं"],
    ["match score", "मिलान अंक"], ["[from dashboard]", "[डैशबोर्ड से]"], ["Last update:", "अंतिम अपडेट:"],
    ["Location:", "स्थान:"], ["Arduino waiting", "Arduino प्रतीक्षा में"], ["Arduino connected", "Arduino जुड़ा है"],
    ["Arduino disconnected", "Arduino डिस्कनेक्ट"], ["waiting for", "प्रतीक्षा:"], ["(missing)", "(अनुपलब्ध)"],
    [" · live: ", " · लाइव: "], ["(default)", "(डिफ़ॉल्ट)"], ["default 6.5", "डिफ़ॉल्ट 6.5"],
    ["weather API", "मौसम API"], ["not specified", "निर्दिष्ट नहीं"], ["irrigated", "सिंचित"], ["rainfed", "वर्षा-आधारित"],
    ["UP plains", "UP मैदानी क्षेत्र"], ["reference", "संदर्भ"], ["last year", "पिछला वर्ष"],
    ["DAP (Di-ammonium phosphate)", "डीएपी (DAP)"], ["Pearl millet (Bajra)", "बाजरा (Pearl millet)"], ["Proso millet", "चेना (Proso millet)"],
    ["Barnyard millet (Sanwa)", "साँवा (Barnyard millet)"], ["Finger millet (Ragi)", "रागी / मंडुआ (Finger millet)"],
    ["Foxtail millet (Kangni)", "कंगनी (Foxtail millet)"], ["Little millet (Kutki)", "कुटकी (Little millet)"],
    ["Kodo millet", "कोदो (Kodo millet)"], ["Sorghum (Jowar)", "ज्वार (Sorghum)"],
  ].sort((a, b) => b[0].length - a[0].length);

  const NUTR = { Nitrogen: "नाइट्रोजन", Phosphorus: "फॉस्फोरस", Phosphorous: "फॉस्फोरस", Potassium: "पोटैशियम" };
  const phr = (s) => { for (const [e, h] of PHRASES) s = s.split(e).join(h); return s; };
  const any = (s) => (EXACT[s] !== undefined ? EXACT[s] : phr(s));

  // ---- dynamic sentences ---------------------------------------------------------------
  // ---- Module 6 crop health (health.js) --------------------------------------------
  Object.assign(EXACT, {
    "Spread & control": "फैलाव और रोकथाम", "Crop setup": "फसल की जानकारी", "Edit": "बदलें", "Save": "सहेजें",
    "What is wrong with this crop?": "इस फसल में क्या दिक्कत है?",
    "Tick what you see on the plants": "पौधों पर जो दिखे उस पर निशान लगाएँ",
    "Most likely cause": "सबसे संभावित कारण", "To be sure, check this": "पक्का करने के लिए यह देखें",
    "Deficiencies that fit these symptoms": "इन लक्षणों से मेल खाती कमियाँ",
    "Every point, and how it was scored": "हर अंक और उसका कारण", "What this used": "यह किन आँकड़ों से बना",
    "How fast can it spread, and how do I stop it?": "यह कितनी तेज़ी से फैल सकता है, और कैसे रोकें?",
    "risk of spreading": "फैलने का खतरा", "Days ahead that suit this disease": "आगे के कितने दिन इस रोग के अनुकूल",
    "One infection cycle": "एक संक्रमण चक्र", "New spots could show from": "नए धब्बे दिख सकते हैं",
    "not published": "प्रकाशित नहीं", "Why the risk is at this level": "खतरा इस स्तर पर क्यों है",
    "How to stop it": "इसे कैसे रोकें", "Do this first — no chemicals": "पहले यह करें — बिना रसायन",
    "What to use, if you spray": "छिड़काव करना हो तो क्या इस्तेमाल करें",
    "Is today good for spraying?": "क्या आज छिड़काव ठीक है?", "good": "ठीक", "careful": "सावधानी", "do not spray": "छिड़काव न करें",
    "Check against a product label": "दवा के लेबल से मिलाएँ", "If you do nothing": "अगर कुछ न करें",
    "No action": "कुछ न करने पर", "Managed as recommended": "सुझाए अनुसार देखभाल करने पर",
    "Weather risk for every disease, with no photo": "बिना फ़ोटो, हर रोग के लिए मौसम का खतरा",
    "Health score now": "अभी का स्वास्थ्य अंक", "Symptoms are": "लक्षण", "not known yet": "अभी पता नहीं",
    "Where this leaf is heading": "यह पत्ती किस ओर जा रही है", "Left as it is": "ऐसे ही छोड़ने पर",
    "Looked after": "देखभाल करने पर", "today": "आज", "Every scan": "सभी स्कैन",
    "Tick two scans to compare them.": "तुलना के लिए दो स्कैन चुनें।", "Save notes": "नोट सहेजें", "Delete": "मिटाएँ",
    "Earlier": "पहले", "Later": "बाद में", "Comparison": "तुलना",
    "How much yield could this cost?": "इससे उपज का कितना नुकसान हो सकता है?",
    "Estimated grain loss": "अनुमानित दाना नुकसान", "kg/ha likely kept": "kg/ha बचने की संभावना", "at risk": "जोखिम में",
    "What the research reports": "शोध क्या कहता है", "No percentage yet": "अभी प्रतिशत नहीं",
    "Count plants for a figure from your own field": "अपने खेत का आँकड़ा पाने के लिए पौधे गिनें",
    "Estimate from my counts": "मेरी गिनती से अनुमान लगाएँ",
    "Pearl millet calendar, stage by stage": "बाजरा कैलेंडर, अवस्था दर अवस्था", "now": "अभी",
    "Diseases": "रोग", "Look for": "क्या देखें", "Pests": "कीट", "Prevention": "बचाव",
    "Disease reports near you": "आपके आसपास रोग की सूचनाएँ", "No cluster nearby": "आसपास कोई समूह नहीं",
    "Report what you found": "जो मिला उसकी सूचना दें", "Send report": "सूचना भेजें",
    "Ask an expert": "विशेषज्ञ से पूछें", "Create request": "अनुरोध बनाएँ", "Your requests": "आपके अनुरोध",
    "Sending online": "ऑनलाइन भेजना", "Kisan Call Centre": "किसान कॉल सेंटर",
    "Ask about this crop · आवाज़ सहायक": "इस फसल के बारे में पूछें · आवाज़ सहायक",
    "Sowing date": "बुवाई की तारीख़", "Days to maturity of your variety": "आपकी किस्म के पकने के दिन",
    "Stage you see in the field": "खेत में दिखने वाली अवस्था", "use the date": "तारीख़ से तय करें",
    "Field size (acres)": "खेत का आकार (एकड़)", "State": "राज्य", "District": "ज़िला",
    "Soil type (moisture limits)": "मिट्टी का प्रकार (नमी सीमा)", "Field name": "खेत का नाम", "not set": "तय नहीं",
    "Sources": "स्रोत", "Source": "स्रोत", "Crop stage": "फसल की अवस्था", "Soil NPK (Module 1)": "मिट्टी NPK (मॉड्यूल 1)",
    "Soil moisture (Module 2)": "मिट्टी की नमी (मॉड्यूल 2)", "Farm weather": "खेत का मौसम",
    "Read answers aloud": "उत्तर बोलकर सुनाएँ", "Read this aloud": "इसे बोलकर सुनाएँ",
    "Speak": "बोलें", "Ask": "पूछें", "Your question": "आपका सवाल",
    "Camera with photo guide": "फ़ोटो गाइड के साथ कैमरा", "Phone camera": "फ़ोन कैमरा", "Field": "खेत",
    "One leaf fills most of the frame; include the spots.": "एक पत्ती फ़्रेम का ज़्यादातर हिस्सा भरे; धब्बे दिखें।",
    "Daylight, no strong shadow or glare; hold still.": "दिन की रोशनी, तेज़ छाया या चमक नहीं; फ़ोन स्थिर रखें।",
    "For white growth (downy mildew) also photograph the underside of the leaf in the morning.":
      "सफ़ेद फफूंद (डाउनी मिल्ड्यू) के लिए सुबह पत्ती के नीचे की तरफ़ की फ़ोटो भी लें।",
    "Disease or deficiency?": "रोग या पोषक तत्व की कमी?", "Spread forecast": "फैलने का अनुमान",
    "Treatment & cost": "इलाज और खर्च", "Spraying weather": "छिड़काव का मौसम", "Health timeline": "फसल स्वास्थ्य समय-रेखा",
    "Yield impact": "उपज पर असर", "Crop calendar": "फसल कैलेंडर", "Disease alerts": "रोग चेतावनी",
    "Expert help": "विशेषज्ञ सहायता", "Voice assistant": "आवाज़ सहायक",
    "Crop stage": "फसल की अवस्था", "Soil NPK": "मिट्टी NPK", "Soil moisture": "मिट्टी की नमी", "Weather": "मौसम",
    "no reading": "रीडिंग नहीं", "no recent reading": "हाल की रीडिंग नहीं", "unavailable": "उपलब्ध नहीं", "forecast live": "पूर्वानुमान चालू",
    "set sowing date (Crop calendar)": "बुवाई की तारीख़ भरें (फसल कैलेंडर)",
    "Disease, pest, nutrient deficiency or weather stress?": "रोग, कीट, पोषक तत्व की कमी या मौसम का तनाव?",
    "What do you see on the plants?": "पौधों पर क्या दिख रहा है?", "Check the cause": "कारण जाँचें",
    "Most likely": "सबसे संभावित", "More information needed": "और जानकारी चाहिए", "Why (every point explained)": "क्यों (हर अंक का कारण)",
    "Disease spread forecast (next 7 days)": "रोग फैलने का अनुमान (अगले 7 दिन)", "Not available": "उपलब्ध नहीं",
    "What is driving the risk": "खतरा किस वजह से है", "Preventive actions": "बचाव के उपाय",
    "What happens if I do nothing?": "अगर मैं कुछ न करूँ तो क्या होगा?", "No action": "कोई उपाय नहीं",
    "Following the recommended practices": "सुझाए गए उपाय अपनाने पर",
    "Treatment recommendation": "इलाज की सलाह", "First: without chemicals": "पहले: बिना रसायन के",
    "Safety and protective equipment": "सुरक्षा और बचाव उपकरण", "Treatment cost calculator": "इलाज खर्च कैलकुलेटर",
    "Product": "दवा", "Field size (acres)": "खेत का आकार (एकड़)", "Number of sprays": "छिड़काव की संख्या",
    "Product price (Rs per kg, from your shop)": "दवा का भाव (रु. प्रति किलो, अपनी दुकान से)",
    "Labour days per acre per spray": "प्रति एकड़ प्रति छिड़काव मज़दूर-दिन", "Labour wage (Rs per day)": "मज़दूरी (रु. प्रति दिन)",
    "Other costs (Rs, e.g. sprayer hire)": "अन्य खर्च (रु., जैसे स्प्रेयर किराया)", "Calculate": "गणना करें",
    "Product needed": "ज़रूरी दवा", "Product cost": "दवा का खर्च", "Labour cost": "मज़दूरी खर्च", "Total (per acre)": "कुल (प्रति एकड़)",
    "Pre-harvest interval": "कटाई से पहले प्रतीक्षा अवधि", "Water per acre": "प्रति एकड़ पानी",
    "Weather and spraying advisory": "मौसम और छिड़काव सलाह", "suitable": "उपयुक्त", "caution": "सावधानी", "not recommended": "उचित नहीं",
    "How this is decided": "यह कैसे तय होता है", "Current score": "अभी का अंक", "Previous score": "पिछला अंक", "Change": "बदलाव",
    "Symptoms are": "लक्षण", "improving": "सुधर रहे हैं", "worsening": "बिगड़ रहे हैं", "stable": "स्थिर",
    "Scan history": "स्कैन इतिहास", "Treatment applied": "किया गया इलाज", "Follow-up observation": "बाद की जाँच",
    "Save notes": "नोट सहेजें", "Delete": "मिटाएँ", "Comparison": "तुलना",
    "Yield impact estimate": "उपज पर असर का अनुमान", "Estimate loss": "नुकसान का अनुमान",
    "Pearl millet crop calendar": "बाजरा फसल कैलेंडर", "Sowing date": "बुवाई की तारीख़",
    "Days to maturity of your variety": "आपकी किस्म के पकने के दिन", "Save crop profile": "फसल जानकारी सहेजें",
    "Disease risks": "रोग का खतरा", "What to look for": "क्या देखें", "Pests": "कीट", "Prevention": "बचाव",
    "Nearby disease alerts": "आसपास रोग की चेतावनी", "Report a disease in your field": "अपने खेत में रोग की सूचना दें",
    "Submit report": "सूचना भेजें", "Disease": "रोग",
    "Ask an expert for a second opinion": "विशेषज्ञ से दूसरी राय लें", "Create expert request": "विशेषज्ञ अनुरोध बनाएँ",
    "Describe the problem": "समस्या बताएँ", "Requests": "अनुरोध", "Kisan Call Centre": "किसान कॉल सेंटर",
    "Next steps": "आगे क्या करें", "Category": "श्रेणी", "Severity (image estimate)": "गंभीरता (फ़ोटो से अनुमान)",
    "Crop health score": "फसल स्वास्थ्य अंक", "Trend (this field)": "रुझान (यह खेत)", "not measurable": "मापा नहीं जा सका",
    "not scored": "अंक नहीं", "need 2 scans": "2 स्कैन चाहिए", "Fungal disease": "फफूंद रोग", "Pest damage": "कीट क्षति",
    "Nutrient deficiency": "पोषक तत्व की कमी", "Environmental stress": "मौसम/पानी का तनाव", "Unknown or inconclusive": "पक्का नहीं कहा जा सकता",
    "Not a diagnosis.": "यह निदान नहीं है।", "Saved to the health timeline.": "स्वास्थ्य समय-रेखा में सहेजा गया।",
    "Take photo": "फ़ोटो लें", "Close": "बंद करें", "Starting camera…": "कैमरा चालू हो रहा है…",
    "Hold still…": "स्थिर रखें…", "Good photo – take it now": "अच्छी फ़ोटो – अब लें",
    "Move closer: one leaf should fill most of the frame.": "पास जाएँ: एक पत्ती फ़्रेम का ज़्यादातर हिस्सा भरे।",
    "Hold still and tap the leaf to focus.": "फ़ोन स्थिर रखें और पत्ती पर टैप करके फ़ोकस करें।",
    "Too dark: move into daylight or out of the shadow.": "बहुत अँधेरा: रोशनी में जाएँ या छाया से हटें।",
    "Too bright: keep the sun behind you.": "बहुत तेज़ रोशनी: सूरज को अपने पीछे रखें।",
    "Glare on the leaf: tilt slightly so sunlight is not reflected.": "पत्ती पर चमक: फ़ोन थोड़ा तिरछा करें।",
    "🎤 Speak": "🎤 बोलें", "Listening…": "सुन रहा है…", "Ask": "पूछें",
    "Voice assistant · आवाज़ सहायक": "आवाज़ सहायक",
    // schemes banner, Mandi & Market Rates, disease farmer card
    "Government schemes for farmers": "किसानों के लिए सरकारी योजनाएँ",
    "Mandi & Market Rates": "मंडी और बाज़ार भाव", "Mandi & Market Rates →": "मंडी और बाज़ार भाव →",
    "Anaj Mandi Rates": "अनाज मंडी भाव", "Fertilizer Rates": "खाद के भाव", "Seed Rates": "बीज के भाव",
    "Market sections": "बाज़ार विभाग", "Mandi prices (per quintal)": "मंडी भाव (प्रति क्विंटल)",
    "Fertilizer rates": "खाद के भाव", "Seed rates": "बीज के भाव", "live": "लाइव",
    "Crop": "फसल", "Date": "तारीख", "District / mandi": "ज़िला / मंडी", "All districts": "सभी ज़िले",
    "All states": "सभी राज्य", "Show prices": "भाव दिखाएँ", "Loading prices…": "भाव लोड हो रहे हैं…",
    "Mandi": "मंडी", "District": "ज़िला", "Variety": "किस्म", "Min": "न्यूनतम", "Max": "अधिकतम",
    "Modal (usual)": "मॉडल (आम भाव)", "vs MSP": "MSP से तुलना",
    "Highest": "सबसे ऊँचा", "Lowest": "सबसे नीचा", "Average": "औसत", "Mandis": "मंडियाँ",
    "Product": "उत्पाद", "Grade": "ग्रेड", "Pack": "पैक", "Price (MRP)": "कीमत (MRP)", "Basis": "आधार",
    "Compare sellers": "विक्रेता तुलना", "Not fixed": "तय नहीं",
    "Disease check": "रोग जाँच", "Crop health score": "फसल स्वास्थ्य अंक", "Can it be cured?": "क्या इलाज संभव है?",
    "How to prevent it": "बचाव कैसे करें", "How to treat it": "इलाज कैसे करें",
    "What to spray and where to buy": "क्या छिड़कें और कहाँ से खरीदें", "Technical details": "तकनीकी विवरण",
    "Raw output": "मूल आउटपुट", "Sources": "स्रोत",
  });

  const PATTERNS = [
    [/^partial: crop skipped: no (.+)$/, (m) => `आंशिक: फसल अनुमान छोड़ा गया, उपलब्ध नहीं: ${m[1].split(", ").map((x) => ({ temperature: "तापमान", humidity: "आर्द्रता", rainfall: "वर्षा" }[x] || x)).join(", ")}`],
    [/^Buy now on (.+)$/, (m) => `${m[1]} पर अभी खरीदें`],
    [/^(\d+) modules$/, (m) => `${m[1]} मॉड्यूल`],
    [/^(\d+) ready · (\d+) pending$/, (m) => `${m[1]} तैयार · ${m[2]} लंबित`],
    [/^Original #(\d+)$/, (m) => `मूल #${m[1]}`],
    [/^(module_\d\d_\w+) · Original #(\d+) · (\w+)$/, (m) => `${m[1]} · मूल #${m[2]} · ${EXACT[m[3]] || m[3]}`],
    [/^(\d+) records?$/, (m) => `${m[1]} रिकॉर्ड`],
    [/^(\d+)\/(\d+) stable readings$/, (m) => `${m[1]}/${m[2]} स्थिर रीडिंग`],
    [/^confidence (.+)$/, (m) => `विश्वास ${m[1]}`],
    [/^Missing (.+)$/, (m) => `अनुपलब्ध: ${any(m[1])}`],
    [/^auto · (.+)$/, (m) => `स्वतः · ${m[1]}`],
    [/^optimal \((.+)\)$/, (m) => `उत्तम (${m[1]})`],
    [/^Pearl millet leaf detected: (.+)\.$/, (m) => `बाजरे की पत्ती मिली: ${any(m[1])}।`],
    [/^(Nitrogen|Phosphorus|Potassium): reading (\S+) mg\/kg vs reference (\S+) mg\/kg \((\S+) kg\/ha converted to mg\/kg\); difference (\S+) -> (.+)\.$/,
      (m) => `${NUTR[m[1]]}: रीडिंग ${m[2]} mg/kg, संदर्भ ${m[3]} mg/kg (${m[4]} kg/ha को mg/kg में बदला गया); अंतर ${m[5]} → ${phr(m[6])}।`],
    [/^(.+) has the closest verified Uttar Pradesh NPK reference \((.+)\)\. Match score (\S+) = (\d+)% NPK similarity \((\S+)\) \+ (\d+)% environment \((\S+)\)\.$/,
      (m) => `${phr(m[1])} का सत्यापित उत्तर प्रदेश NPK संदर्भ सबसे नज़दीक है (${phr(m[2])})। मिलान अंक ${m[3]} = ${m[4]}% NPK समानता (${m[5]}) + ${m[6]}% पर्यावरण (${m[7]})।`],
    [/^Closest Uttar Pradesh NPK reference: (.+)$/, (m) => `सबसे नज़दीकी उत्तर प्रदेश NPK संदर्भ: ${phr(m[1])}`],
    [/^Environment: cultivation suitability (\S+) \((.+)\)\.$/, (m) => `पर्यावरण: खेती उपयुक्तता ${m[1]} (${phr(m[2])})।`],
    [/^NPK: actual readings vs reference \((.+)\)$/, (m) => `NPK: वास्तविक रीडिंग बनाम संदर्भ (${phr(m[1])})`],
  ];

  function translate(s) {
    const t = s.trim();
    if (!t || !/[A-Za-z]/.test(t)) return s;
    let out = EXACT[t];
    if (out === undefined) {
      for (const [re, fn] of PATTERNS) {
        const m = t.match(re);
        if (m) { out = fn(m); break; }
      }
    }
    if (out === undefined) out = phr(t);
    return out === t ? s : s.replace(t, out);
  }

  // ---- DOM ----------------------------------------------------------------------------
  const SKIP = "pre,code,script,style,textarea,[data-i18n-skip]";
  const ATTRS = ["placeholder", "title", "aria-label"];
  const rec = new WeakMap(); // text node -> {en, shown}

  function doText(n) {
    const el = n.parentElement;
    if (!el || el.closest(SKIP)) return;
    let r = rec.get(n);
    if (!r || n.nodeValue !== r.shown) { r = { en: n.nodeValue }; rec.set(n, r); } // new English text
    const want = lang === "hi" ? translate(r.en) : r.en;
    r.shown = want;
    if (n.nodeValue !== want) n.nodeValue = want;
  }
  function doAttrs(el) {
    if (el.closest && el.closest(SKIP)) return;
    for (const a of ATTRS) {
      if (!el.hasAttribute || !el.hasAttribute(a)) continue;
      const k = `data-i18n-${a}`;
      const cur = el.getAttribute(a);
      if (!el.hasAttribute(k) || cur !== el.getAttribute(k + "-shown")) el.setAttribute(k, cur);
      const want = lang === "hi" ? translate(el.getAttribute(k)) : el.getAttribute(k);
      el.setAttribute(k + "-shown", want);
      if (cur !== want) el.setAttribute(a, want);
    }
  }
  function walk(root) {
    if (root.nodeType === 3) return doText(root);
    if (root.nodeType !== 1) return;
    doAttrs(root);
    const w = document.createTreeWalker(root, NodeFilter.SHOW_TEXT);
    let n;
    while ((n = w.nextNode())) doText(n);
    root.querySelectorAll("[placeholder],[title],[aria-label]").forEach(doAttrs);
  }
  function apply() {
    document.documentElement.lang = lang === "hi" ? "hi" : "en";
    if (!document.documentElement.dataset.titleEn) document.documentElement.dataset.titleEn = document.title;
    document.title = lang === "hi" ? translate(document.documentElement.dataset.titleEn) : document.documentElement.dataset.titleEn;
    walk(document.body);
    document.querySelectorAll(".lang-btn").forEach((b) => b.setAttribute("aria-pressed", b.dataset.lang === lang ? "true" : "false"));
  }

  window.setLanguage = function (l) {
    lang = l === "hi" ? "hi" : "en";
    localStorage.setItem(KEY, lang);
    apply();
    document.dispatchEvent(new CustomEvent("vrps:lang", { detail: lang })); // bilingual data (schemes, mandi, disease card) re-renders
  };
  window.vrpsLang = () => lang;
  window.vrpsT = translate; // for dialogs

  // Dialog text (the DELETE confirmation keeps the English word DELETE)
  const DIALOGS = {
    "This permanently deletes ALL saved predictions.\nDownload the complete history first if you need it.\n\nType DELETE to confirm:":
      "इससे सभी सहेजे गए अनुमान स्थायी रूप से मिट जाएँगे।\nज़रूरत हो तो पहले पूरा इतिहास डाउनलोड कर लें।\n\nपुष्टि के लिए DELETE लिखें:",
  };
  const _prompt = window.prompt.bind(window);
  window.prompt = (msg, def) => _prompt(lang === "hi" && DIALOGS[msg] ? DIALOGS[msg] : msg, def);

  function start() {
    apply();
    new MutationObserver((muts) => {
      for (const m of muts) {
        if (m.type === "characterData") doText(m.target);
        else if (m.type === "attributes") doAttrs(m.target);
        else m.addedNodes.forEach(walk);
      }
    }).observe(document.body, { childList: true, subtree: true, characterData: true, attributes: true, attributeFilter: ATTRS });
  }
  if (document.readyState === "loading") document.addEventListener("DOMContentLoaded", start);
  else start();
})();
