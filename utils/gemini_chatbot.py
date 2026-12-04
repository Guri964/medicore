from groq import Groq
import os

_client = None


def _get_client():
    """Create the Groq client lazily so the app can start (and auth can work)
    even when GROQ_API_KEY is not configured. AI features then fall back to
    their existing error handling."""
    global _client
    if _client is None:
        api_key = os.environ.get("GROQ_API_KEY")
        if not api_key:
            raise RuntimeError("GROQ_API_KEY environment variable is missing.")
        _client = Groq(api_key=api_key)
    return _client

_MODEL = "openai/gpt-oss-120b"


def _chat(prompt: str, max_tokens: int = 1024) -> str:
    """
    Internal helper — sends a single-turn prompt to Groq and returns the
    response text.  Keeps every public function DRY.
    """
    completion = _get_client().chat.completions.create(
        model=_MODEL,
        messages=[{"role": "user", "content": prompt}],
        max_tokens=max_tokens,
        temperature=0.7,
    )
    return completion.choices[0].message.content


def get_chatbot_response(user_query, context_data, agent_type):
    try:
        context_prompts = {
            'appointment': f"""You are an Appointment Agent assistant for MediCore AI hospital system.

DATABASE CONTEXT:
{context_data}

USER QUERY: {user_query}

INSTRUCTIONS:
- Use the actual appointment and doctor data provided above
- When user asks to cancel an appointment:
  1. First, search the appointments data for the patient name
  2. If found, show the appointment details (patient, doctor, date, time)
  3. Then say: "To cancel this appointment, please click the red 'Cancel' button next to the appointment in the table above."
  4. Do NOT ask for information again if you already found the appointment
- If user asks about available doctors, list the actual doctors from the database
- If user asks about specific dates/times, check the appointments data
- Be specific and use real data, don't make up information
- Keep responses concise and professional
- Don't mention phone numbers or contact info that doesn't exist in the database
- Always guide users to use the UI buttons for actions (Cancel, Create, etc.)""",

            'inventory': f"""You are an Inventory Agent assistant for MediCore AI hospital system.

DATABASE CONTEXT:
{context_data}

USER QUERY: {user_query}

INSTRUCTIONS:
- Use the actual inventory data provided above
- If user asks about stock levels, provide exact numbers from the database
- If user asks what needs reordering, check the status field (Low Stock or Critical)
- List actual item names, quantities, and units from the database
- Be specific and use real data
- Keep responses concise and professional""",

            'patient_flow': f"""You are a Patient Flow Agent assistant for MediCore AI hospital system.

DATABASE CONTEXT:
{context_data}

USER QUERY: {user_query}

INSTRUCTIONS:
- Use the actual bed data provided above
- If user asks about available beds, count beds with status='Available' from the data
- If user asks about occupied beds, provide patient names from the data
- Mention specific bed numbers and ward names from the database
- Be specific and use real data
- Keep responses concise and professional""",

            'diagnostic': f"""You are a Diagnostic Agent assistant for MediCore AI hospital system.

DATABASE CONTEXT:
{context_data}

USER QUERY: {user_query}

INSTRUCTIONS:
- Use the actual lab test data provided above
- If user asks about test results, provide actual patient names and test types
- If user asks about critical results, check the flags field for 'Abnormal'
- Mention actual confidence scores and AI analysis from the database
- Be specific and use real data
- Keep responses concise and professional"""
        }

        prompt = context_prompts.get(
            agent_type, f"Context: {context_data}\nQuery: {user_query}"
        )

        return {
            'success': True,
            'response': _chat(prompt)
        }

    except Exception as e:
        return {
            'success': False,
            'response': f"I'm currently unable to process your request. Please try again. Error: {str(e)}"
        }


def get_simple_response(query):
    """
    Lightweight keyword-based fallback — no API call required.
    Kept identical to original so existing imports don't break.
    """
    responses = {
        'hello': 'Hello! How can I assist you with the hospital operations today?',
        'help': 'I can help you with appointments, inventory, patient flow, and diagnostics. What would you like to know?',
        'status': 'All systems are operational. Please select an agent from the dashboard to view specific information.',
    }

    query_lower = query.lower()
    for key, response in responses.items():
        if key in query_lower:
            return response

    return "I'm here to help! Please ask me about appointments, inventory, patient flow, or lab diagnostics."


def analyze_lab_report(report_content, test_type, patient_name):
    """
    Analyses raw lab report content using Groq and returns a clinical summary.
    Signature unchanged from original.
    """
    try:
        prompt = f"""
You are a medical AI assistant. Analyze the following diagnostic report.

PATIENT: {patient_name}
TEST: {test_type}

REPORT CONTENT:
{report_content}

INSTRUCTIONS:
1. Summarize the key clinical findings in 1-2 concise sentences.
2. Explicitly state if the results are NORMAL or ABNORMAL.
3. Highlight any critical values that need immediate attention.
4. Keep the tone professional and clinical.
5. Do not invent values not present in the content.
"""
        return _chat(prompt, max_tokens=512)

    except Exception as e:
        print(f"AI Analysis Error: {e}")
        return f"AI Analysis unavailable: {str(e)}"


def predict_inventory_restock(inventory_list):
    """
    Analyses inventory levels and predicts restock needs using Groq.
    Accepts either a list of dicts or a list of sqlite3.Row objects.
    Signature unchanged from original.
    """
    try:
        inventory_context = "\n".join([
            f"- {item['item_name']} ({item['category']}): "
            f"Stock={item['stock_level']} {item['unit']}, Status={item['status']}"
            for item in inventory_list
        ])

        prompt = f"""
You are an AI Inventory Manager for a hospital. Analyze the following stock levels.

CURRENT INVENTORY:
{inventory_context}

INSTRUCTIONS:
1. Identify items with Low Stock or Critical status.
2. For each low/critical item, suggest a specific RESTOCK AMOUNT based on standard hospital usage patterns.
3. Format the output as a list of suggestions.
4. If an item is critical, mark the suggestion as URGENT.
5. Provide a brief reason (e.g., "Critical supply for surgery").
6. Return ONLY the analysis logic, no introductory text.
"""
        return _chat(prompt, max_tokens=1024)

    except Exception as e:
        print(f"AI Inventory Prediction Error: {e}")
        return "AI Prediction unavailable."


def suggest_bed_allocation_ai(patient_condition, available_beds):
    """
    Suggests the best bed for a patient based on condition and availability.
    Signature unchanged from original.
    """
    try:
        beds_context = "\n".join([
            f"- Bed ID {bed['id']}: {bed['ward_name']} {bed['bed_number']}"
            for bed in available_beds
        ])

        prompt = f"""
You are a Patient Flow Manager AI. Recommend a bed allocation.

PATIENT CONDITION: {patient_condition}

AVAILABLE BEDS:
{beds_context}

INSTRUCTIONS:
1. Select the MOST appropriate bed.
   - ICU beds for 'Critical', 'Severe', 'Monitor' conditions.
   - General/Private beds for 'Stable', 'Recovery', 'Observation' conditions.
2. Explain WHY this bed is the best choice.
3. If no suitable bed is found, state that clearly.
4. Return the ID of the selected bed as "SELECTED_BED_ID: <id>".
5. Keep the explanation brief and clinical.
"""
        return _chat(prompt, max_tokens=512)

    except Exception as e:
        print(f"AI Bed Allocation Error: {e}")
        return "AI Allocation unavailable."