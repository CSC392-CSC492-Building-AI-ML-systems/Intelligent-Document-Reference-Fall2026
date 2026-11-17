"""Model 0, the event boundary classifier, served on CPU (KAN-50).

``POST /boundary`` takes the last 15 Parser 0 chunks and answers whether the last one starts a new
event. Inference runs in a llama.cpp server on loopback (Phi-4 Q4_K_M GGUF plus the Model 0 LoRA,
see runtime/serve/model0.sh). This is the one model call that does not go through the router: it is a
two-label classifier, not a chat call (docs/KAN-8-model-deployment.md section 2.1).
"""
