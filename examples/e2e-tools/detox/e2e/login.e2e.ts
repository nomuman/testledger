describe('Detox login', () => {
  it('opens home', async () => {
    await device.launchApp();
    await element(by.id('login')).tap();
    await expect(element(by.id('home'))).toBeVisible();
  });
});
