import React from 'react';
import {createRoot} from 'react-dom/client';
import {registerSW} from 'virtual:pwa-register';
import App from './App';
import './style.css';

const update=registerSW({onNeedRefresh(){window.dispatchEvent(new Event('avatar-update-ready'))}});
window.addEventListener('avatar-update-apply',()=>void update(true));
createRoot(document.getElementById('root')!).render(<React.StrictMode><App/></React.StrictMode>);
