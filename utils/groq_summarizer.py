import os
import json
from groq import Groq

def generate_soap_draft(raw_notes):
    """
    Sends raw clinical notes to Groq to structure into JSON SOAP format.
    Strictly constrained to avoid hallucinating medical data.
    """
    api_key = os.environ.get("GROQ_API_KEY")
    if not api_key:
        raise ValueError("GROQ_API_KEY environment variable is missing.")

    client = Groq(api_key=api_key)

    prompt = f"""
    You are a medical AI assistant. Your strict task is to summarize the following raw clinical notes into a structured SOAP format.
    
    CRITICAL RULES:
    1. Summarize ONLY the doctor's supplied information.
    2. NEVER invent diagnoses, symptoms, medications, test results, or clinical facts.
    3. If information for a specific section is entirely missing, explicitly write "Not provided in notes."
    4. Return the output as valid JSON with exactly four keys: "subjective", "objective", "assessment", "plan".

    RAW NOTES:
    {raw_notes}
    """

    try:
        chat_completion = client.chat.completions.create(
            messages=[
                {"role": "system", "content": "You output strict, safe JSON."},
                {"role": "user", "content": prompt}
            ],
            model="openai/gpt-oss-120b", 
            response_format={"type": "json_object"}
        )
        content = chat_completion.choices[0].message.content
        return json.loads(content)
    except Exception as e:
        print(f"[GROQ ERROR] SOAP generation failed: {e}")
        return {
            "subjective": "Error generating draft.",
            "objective": "Error generating draft.",
            "assessment": "Error generating draft.",
            "plan": "Error generating draft."
        }