import { browser, expect } from '@wdio/globals';

describe('WebdriverIO login', () => {
  it('opens home', async () => {
    await browser.url('/login');
    await $('#login').waitForDisplayed();
    await expect($('#home')).toBeDisplayed();
  });
});
