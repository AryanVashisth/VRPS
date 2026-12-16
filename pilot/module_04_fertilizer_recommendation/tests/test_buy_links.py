from src.infer import FertilizerModel


def test_every_model_label_has_buy_links():
    m = FertilizerModel()
    for name in m.labels.values():
        b = m.buy_links(name)
        assert b is not None, name
        assert b["price"] is None and b["price_status"] == "not_verified"
        urls = [l["url"] for l in b["links"]]
        assert urls[0].startswith("https://www.amazon.in/s?k=") and urls[1].startswith("https://www.flipkart.com/search?q=")


def test_prediction_includes_buy_links_for_predicted_fertilizer():
    r = FertilizerModel().predict_one({"Temperature": 26, "Humidity": 52, "Moisture": 38, "Nitrogen": 37,
                                       "Potassium": 0, "Phosphorous": 0, "Soil Type": "Sandy", "Crop Type": "Maize"})
    assert r["fertilizer"] == "Urea" and r["buy"]["product"] == "Urea" and len(r["buy"]["links"]) == 2


def test_unknown_name_gives_none():
    assert FertilizerModel.buy_links("Not a fertilizer") is None
