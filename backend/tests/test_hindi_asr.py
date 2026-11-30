import pytest

from app.lang.asr import repair_hindi_asr


@pytest.mark.parametrize("text", (
    "कितना बजा है",
    "गली में 2 दुकान हैं",
    "नीतू ने 2 मैगी वापस किए",
    "चावल भी",
    "कथा सुनाओ",
    "स्टॉप में आ जाओ",
    "स्टॉप में 5 किलो दाल है",
    "1 लीटर दूध, और तो ब्रेड है",
    "लक्ष्मी को 100 यूपीआई से भेजें",
))
def test_hindi_asr_repairs_leave_ordinary_utterances_alone(text):
    assert repair_hindi_asr(text) == text
