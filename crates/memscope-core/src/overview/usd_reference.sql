-- Standard-speed Codex token rates in USD per million, checked 2026-12-24.
-- https://help.openai.com/en/articles/20001415-chatgpt-rate-card-for-enterprise-usd-pricing
-- Use this reference snapshot for comparisons. The receipt remains the
-- authority for purchased Credits and dispatch estimates.
, usd_reference(model, input_rate, cache_rate, output_rate) AS (
    VALUES
        ('gpt-6.3-astra', 8.00, 0.40, 40.00),
        ('gpt-6.2-astra', 8.00, 0.40, 40.00),
        ('gpt-6-astra', 10.00, 1.00, 50.00),
        ('gpt-6.2-sol', 2.00, 0.10, 10.00),
        ('gpt-6.1-sol', 2.00, 0.10, 10.00),
        ('gpt-6.1-terra', 1.00, 0.05, 5.00),
        ('gpt-6-sol', 2.00, 0.20, 10.00),
        ('gpt-6-luna', 0.10, 0.01, 0.50),
        ('gpt-5.6-sol', 5.00, 0.50, 30.00),
        ('gpt-5.6-terra', 2.00, 0.20, 12.00),
        ('gpt-5.6-luna', 0.20, 0.02, 1.20)
)
