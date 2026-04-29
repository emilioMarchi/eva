import asyncio
from src.core.system_kernel import kernel

async def test_kernel():
    print("🧪 Testing EvaSystemKernel (Phase 7.1)...")
    
    # 1. Test Process Management
    print("\n--- Testing Process Management ---")
    pid = kernel.spawn_process("Test Task")
    print(f"✅ Process spawned with PID: {pid}")
    
    await kernel.update_process(pid, "COMPLETED", result={"status": "success", "data": "Test Data"})
    proc = kernel.process_table[pid]
    print(f"✅ Process status updated to: {proc.status} with result: {proc.result}")

    # 2. Test Context Buffer
    print("\n--- Testing Context Buffer ---")
    session_id = "test_session_123"
    kernel.push_to_buffer(session_id, pid, {"content": "Technical result 1", "details": "Some JSON data"})
    kernel.push_to_buffer(session_id, pid, {"content": "Technical result 2", "details": "More JSON data"})
    
    buffer_data = kernel.pop_buffer(session_id)
    print(f"✅ Retrieved {len(buffer_data)} items from buffer.")
    
    # 3. Test Executive Summary
    print("\n--- Testing Executive Summary ---")
    # Simulating logs extracted from the buffer
    logs = [{"content": {"result": "success", "files": ["a.txt", "b.txt"]}}, 
            {"content": "Detailed error in line 45 of file x.py"}]
    
    summary = kernel.generate_executive_summary(logs)
    print(f"✅ Generated Summary:\n{summary}")

if __name__ == "__main__":
    asyncio.run(test_kernel())
