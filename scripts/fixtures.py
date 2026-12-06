"""Deterministic fake speech adapter fixtures, not actual spoken language."""
import io,math,struct,wave
def tone(marker=2400):
    buf=io.BytesIO()
    with wave.open(buf,'wb') as wav:
        wav.setnchannels(1);wav.setsampwidth(2);wav.setframerate(16000)
        samples=[marker]+[int(3000*math.sin(i*2*math.pi*440/16000)) for i in range(15999)]
        wav.writeframes(struct.pack('<'+'h'*len(samples),*samples))
    return buf.getvalue()
