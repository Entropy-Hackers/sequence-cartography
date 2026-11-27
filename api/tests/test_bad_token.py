def test_a_token_signed_with_another_key_means_logged_out(client):
    forged = "eyJhbGciOiJIUzI1NiJ9.eyJzdWIiOiJ4In0.abc"
    response = client.get("/api/projects", headers={"Authorization": f"Bearer {forged}"})
    assert response.status_code == 401
