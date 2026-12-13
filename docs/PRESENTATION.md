# Chalk Monitor · Replacement Slide Copy & Demo Script

## Slide 1 · Title & Problem
**Chalk Monitor: Kannada Voice & Classroom Example Assistant**
- Teachers need quick, relatable everyday examples for ordinary school topics.
- Children understand faster when concepts are explained in natural, everyday Kannada—even when they ask in English or a mix of both.

## Slide 2 · How It Works (Single Clean Screen)
- **Ask by typing or speaking:** Open to one clean screen with a question box, microphone, live transcript, and **Start fresh**.
- **Any school topic, Kannada-first answers:** Understands Kannada, English, or mixed input and responds in simple, conversational Kannada.
- **Same session for follow-ups:** Ask for a simpler explanation, a different example, or switch topics without losing context.
- **Dual Gemini Live backend:** Server-side selection between **Gemini Developer API** (AI Studio key) and **Vertex AI** (Cloud project, `asia-south1` Mumbai or chosen region, and ADC), with no silent fallback.

## Slide 3 · Demo Flow
1. **Teacher asks for an example (typed or spoken):**
   - *"Give me a simple Class 5 classroom example to explain evaporation."*
   - Chalk Monitor responds in natural Kannada with a familiar everyday example.
2. **Follow-up for a different example:**
   - *"Can you give me a different example using something at home?"*
   - Stays in the same Gemini Live session and responds in Kannada with a second example.
3. **Child switches to an unrelated topic:**
   - *"Why do plants need sunlight?"* (or *"ಸಸ್ಯಗಳಿಗೆ ಸೂರ್ಯನ ಬೆಳಕು ಯಾಕೆ ಬೇಕು?"*)
   - Switches topics smoothly in the same session, explaining in simple Kannada.

## Short Demo Script (60–75 seconds)
1. **0:00–0:15 · Intro:**
   - Show the single screen and the non-secret status label (backend + `gemini-3.8-live`).
   - *"Chalk Monitor helps teachers find relatable classroom examples and helps children understand school topics in natural Kannada."*
2. **0:15–0:35 · Teacher asks for Class 5 evaporation example:**
   - Type or speak: *"Give me a simple Class 5 classroom example to explain evaporation."*
   - Show the Kannada response in the transcript (and audio if live mic/speaker is active).
3. **0:35–0:50 · Ask for a different example:**
   - Follow up in the same session: *"Give me a different example from home."*
   - Point out that follow-ups stay on the same backend and context.
4. **0:50–1:10 · Switch to an unrelated topic:**
   - Ask: *"Why do plants need sunlight?"*
   - Show that Chalk Monitor switches topics naturally in Kannada without any fixed script.
5. **1:10–1:15 · Close:**
   - Click **Start fresh** to show a clean reset.

*(Note: Do not claim measured learning gains, public deployment, or live audio verification unless directly demonstrated.)*
