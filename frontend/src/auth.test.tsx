import React from 'react';
import {render,screen} from '@testing-library/react';
import userEvent from '@testing-library/user-event';
import {describe,it,expect,vi,afterEach} from 'vitest';
import {AuthPanel} from './AuthPanel';
afterEach(()=>{vi.unstubAllGlobals();vi.restoreAllMocks()});

describe('ASU ID local student accounts',()=>{
 it('registers an ASU ID and chosen password without a role selector',async()=>{
  const fetcher=vi.fn().mockResolvedValue(new Response(JSON.stringify({id:'testid',name:'testid',role:'student'})));
  vi.stubGlobal('fetch',fetcher);const done=vi.fn().mockResolvedValue(undefined);render(<AuthPanel onAuthenticated={done}/>);const user=userEvent.setup();
  await user.click(screen.getByRole('button',{name:/Create student account/}));
  await user.type(screen.getByLabelText('ASU ID'),'testid');await user.type(screen.getByLabelText('Choose a password'),'chosen by student');await user.type(screen.getByLabelText('Confirm password'),'chosen by student');
  await user.click(screen.getByRole('button',{name:/Create account & continue/}));
  expect(fetcher.mock.calls[0][0]).toBe('/api/auth/register');
  expect(JSON.parse(fetcher.mock.calls[0][1].body)).toEqual({username:'testid',password:'chosen by student',confirm_password:'chosen by student'});
  expect(done).toHaveBeenCalledWith({id:'testid',name:'testid',role:'student'});
 });
 it('catches mismatched passwords before sending a request',async()=>{
  const fetcher=vi.fn();vi.stubGlobal('fetch',fetcher);render(<AuthPanel onAuthenticated={vi.fn()}/>);const user=userEvent.setup();
  await user.click(screen.getByRole('button',{name:/Create student account/}));await user.type(screen.getByLabelText('ASU ID'),'testid');await user.type(screen.getByLabelText('Choose a password'),'one');await user.type(screen.getByLabelText('Confirm password'),'two');await user.click(screen.getByRole('button',{name:/Create account & continue/}));
  expect(screen.getByRole('alert').textContent).toContain('Passwords do not match');expect(fetcher).not.toHaveBeenCalled();
 });
 it('signs returning students in with the same ASU ID and password',async()=>{
  const fetcher=vi.fn().mockResolvedValue(new Response(JSON.stringify({id:'existingid',name:'existingid',role:'student'})));vi.stubGlobal('fetch',fetcher);const done=vi.fn().mockResolvedValue(undefined);render(<AuthPanel onAuthenticated={done}/>);const user=userEvent.setup();
  await user.type(screen.getByLabelText('ASU ID'),'existingid');await user.type(screen.getByLabelText('Password'),'existing password');await user.click(screen.getByRole('button',{name:/Sign in/}));
  expect(fetcher.mock.calls[0][0]).toBe('/api/auth/login');expect(done).toHaveBeenCalled();
 });
});
