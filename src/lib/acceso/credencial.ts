/**
 * Credencial de acceso (generada por recuperación soberana).
 * Solo contiene una sal aleatoria y el hash PBKDF2-SHA256; nunca la contraseña.
 */
export const CREDENCIAL = {
  usuario: "soberano",
  sal: "q//xEZCeLlorihByKS/KiA==",
  iteraciones: 310000,
  hash: "a09f09ed7d13cc87e117489838db0df3dc1a64bbf287dd9bda062c7b7602c6b3",
};
