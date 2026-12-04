from database.db_setup import get_db_connection
from datetime import datetime, timedelta
import random

def get_all_inventory():
    conn = get_db_connection()
    inventory = conn.execute('SELECT * FROM inventory ORDER BY status, stock_level').fetchall()
    conn.close()
    return inventory

def get_inventory_stats():
    conn = get_db_connection()
    
    total_items = conn.execute('SELECT COUNT(*) FROM inventory').fetchone()[0]
    
    low_stock = conn.execute('''
        SELECT COUNT(*) FROM inventory WHERE status = "Low Stock"
    ''').fetchone()[0]
    
    critical = conn.execute('''
        SELECT COUNT(*) FROM inventory WHERE status = "Critical"
    ''').fetchone()[0]
    
    pending_approval = conn.execute('''
        SELECT COUNT(*) FROM inventory WHERE ai_prediction LIKE "Approval Needed%"
    ''').fetchone()[0]
    
    conn.close()
    
    return {
        'total_items': total_items,
        'low_stock': low_stock,
        'critical': critical,
        'pending_approval': pending_approval
    }

from utils.gemini_chatbot import predict_inventory_restock

def predict_stock_needs():
    """
    AI Logic to scan inventory and predict restocking needs using Gemini.
    """
    conn = get_db_connection()
    inventory = conn.execute('SELECT * FROM inventory').fetchall()
    
    # Get AI Analysis for the whole inventory state
    ai_analysis_text = predict_inventory_restock(inventory)
    
    updates = []
    
    # We will attach relevant parts of the analysis to specific items if possible,
    # or just generic updates. Since mapping text back to items is hard without JSON,
    # we'll refine the prompt approach or simpler: Update items that are low with a generic
    # "AI Analysis: [Summary]" derived from the big text, or just loop as before but 
    # use AI text for the `ai_prediction` field.
    
    # improved approach: iterate items, if low, generate specific prediction?
    # No, too many calls.
    # Let's stick to the list logic but inject the FULL analysis into a system log or 
    # update the items that are low with a flag. 
    
    # For this demo, let's keep the loop but use the AI text if it mentions the item,
    # or just use a simpler per-item AI generation if the list is small (it is small).
    
    for item in inventory:
        stock = item['stock_level']
        
        if stock < 50:
            # We'll use the big analysis if it contains the item name, or fall back
            suggestion = "Restock suggested"
            for line in ai_analysis_text.split('\n'):
                if item['item_name'] in line:
                    suggestion = line.strip()
                    break
            
            # Simulated restock amount for the "Approve" button logic
            suggested_restock = 50 
            if 'Critical' in item['status']: suggested_restock = 100
            
            new_prediction = f"AI Insight: {suggestion}"
            
            conn.execute('UPDATE inventory SET ai_prediction = ? WHERE id = ?', 
                       (new_prediction, item['id']))
            
            updates.append({
                'item_name': item['item_name'],
                'current_stock': stock,
                'suggested': suggested_restock,
                'reason': suggestion
            })
            
    conn.commit()
    conn.close()
    return updates

def approve_restock(item_id):
    """
    Admin approves the AI's restocking suggestion.
    """
    conn = get_db_connection()
    item = conn.execute('SELECT * FROM inventory WHERE id = ?', (item_id,)).fetchone()
    
    if not item:
        conn.close()
        return {'success': False, 'message': 'Item not found'}
    
    prediction = item['ai_prediction']
    if "Approval Needed" in str(prediction):
        # Extract amount from string like "Approval Needed: Restock +120 ..."
        try:
            amount_str = prediction.split('+')[1].split()[0]
            add_amount = int(amount_str)
            
            new_stock = item['stock_level'] + add_amount
            new_status = 'In Stock' if new_stock > 100 else 'Low Stock'
            
            conn.execute('''
                UPDATE inventory 
                SET stock_level = ?, status = ?, ai_prediction = ?, last_updated = ?
                WHERE id = ?
            ''', (new_stock, new_status, 'Stock Level Optimal', datetime.now().strftime('%Y-%m-%d'), item_id))
            
            conn.commit()
            conn.close()
            return {'success': True, 'message': f'Restock approved. Added {add_amount} units.'}
        except:
            conn.close()
            return {'success': False, 'message': 'Could not parse restock amount'}
            
    conn.close()
    return {'success': False, 'message': 'No pending approval found'}

def add_inventory_item(item_name, category, stock_level, unit, supplier, expiry_date):
    # This might be deprecated if we want fully AI managed, 
    # but keeping for Admin manual overrides if absolutely needed
    conn = get_db_connection()
    
    status = 'In Stock'
    if stock_level < 50:
        status = 'Low Stock'
    if stock_level < 30:
        status = 'Critical'
    
    ai_prediction = 'Monitoring usage pattern'
    if status in ['Low Stock', 'Critical']:
        ai_prediction = 'Urgent reorder recommended'
    
    conn.execute('''
        INSERT INTO inventory (item_name, category, stock_level, unit, supplier, status, 
                              expiry_date, last_updated, ai_prediction)
        VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?)
    ''', (item_name, category, stock_level, unit, supplier, status, expiry_date, 
          datetime.now().strftime('%Y-%m-%d'), ai_prediction))
    
    conn.commit()
    conn.close()
    
    return {
        'success': True,
        'message': 'Inventory item added'
    }

def update_stock_level(item_id, new_stock_level):
    # Manual update
    conn = get_db_connection()
    conn.execute('''
        UPDATE inventory 
        SET stock_level = ?, last_updated = ?
        WHERE id = ?
    ''', (new_stock_level, datetime.now().strftime('%Y-%m-%d'), item_id))
    conn.commit()
    conn.close()
    return {'success': True}